#!/usr/bin/env python3
"""Single CollarPet owner for BLE scan, GATT sessions and PT35 advertising."""
import asyncio
import json
import logging
import os
from pathlib import Path
import signal
import time

LOG = logging.getLogger('collarpet-ble')
SOCKET = '/run/collarpet-ble/broker.sock'
BEACON_FLAG = Path('/etc/collarpet/ble-beacon.enabled')


def packed(device, adv):
    return {'event': 'advertisement', 'device': {'address':device.address, 'name':device.name},
            'advertisement': {'local_name':adv.local_name, 'rssi':adv.rssi,
                              'service_uuids': list(adv.service_uuids or []),
                              'manufacturer_data':{str(k):bytes(v).hex() for k,v in adv.manufacturer_data.items()},
                              'service_data':{str(k):bytes(v).hex() for k,v in adv.service_data.items()}}}


class Broker:
    def __init__(self, scanner_factory, client_factory, beacon, beacon_allowed=lambda: BEACON_FLAG.exists() or Path('/run/collarpet-beacon-trial.enabled').exists(), friend=None):
        self.scanner_factory, self.client_factory = scanner_factory, client_factory
        self.beacon, self.beacon_allowed = beacon, beacon_allowed
        self.friend, self.friend_user, self.friend_fault = friend, None, ''
        self.lock = asyncio.Lock()
        self.sessions = set()
        self.subscribers = set()
        self.beacon_users = set()
        self.scanner = None
        self.scanning = False
        self.scan_fault = ''
        self.gatt_fault = ''
        self.beacon_fault = ''
        self.devices = {}
        self.owners = {}
        self.cooldowns = {}

    async def bounded(self, awaitable, seconds=12):
        return await asyncio.wait_for(awaitable, seconds)

    def advertisement(self, device, adv):
        now = time.monotonic()
        self.devices[device.address.lower()] = (device, now)
        if len(self.devices) > 2048:
            self.devices = {key: value for key,value in self.devices.items() if now-value[1]<60}
        message = packed(device, adv)
        for session in tuple(self.subscribers):
            session.send(message, disposable=True)

    async def stop_scan(self):
        if self.scanner is not None and self.scanning:
            self.scanning = False
            try:
                await self.bounded(self.scanner.stop())
            except Exception as exc:
                self.scan_fault = str(exc)
                raise

    async def reconcile_scan(self):
        if not self.subscribers:
            await self.stop_scan()
            return
        if self.scanning:
            return
        if self.scan_fault:
            raise RuntimeError('Scanner fault latched; manual service restart required: ' + self.scan_fault)
        if self.scanner is None:
            self.scanner = self.scanner_factory(detection_callback=self.advertisement)
        try:
            await self.bounded(self.scanner.start())
            self.scanning = True
        except Exception as exc:
            self.scan_fault = str(exc)
            # Do not retry StartDiscovery indefinitely on a stuck controller.
            for session in tuple(self.subscribers):
                session.send({'event':'scanner_fault','error':self.scan_fault})
            raise

    async def resume_scan(self):
        try:
            await self.reconcile_scan()
        except Exception:
            LOG.exception('scanner did not resume')

    async def reconcile_beacon(self):
        wanted = bool(self.beacon_users) and self.beacon_allowed()
        if wanted and not self.beacon.active:
            if self.beacon_fault:
                raise RuntimeError('Beacon fault latched: ' + self.beacon_fault)
            await self.stop_scan()
            try:
                await self.bounded(self.beacon.start())
            except Exception as exc:
                self.beacon_fault = str(exc)
                self.beacon.close()
                raise
            finally:
                await self.resume_scan()
        elif not wanted and self.beacon.active:
            try:
                await self.bounded(self.beacon.stop())
            except Exception as exc:
                self.beacon_fault = str(exc)
                self.beacon.close()
                raise

    async def set_friend(self, session, payload):
        """Broadcast the mood for the Print Pet. A fault here affects nothing else."""
        if self.friend is None or not self.beacon_allowed():
            raise RuntimeError('Friend broadcast is not enabled')
        if self.friend_fault:
            raise RuntimeError('Friend fault latched: ' + self.friend_fault)
        if not self.friend.active:
            await self.stop_scan()
            try:
                await self.bounded(self.friend.start())
            except Exception as exc:
                self.friend_fault = str(exc)
                self.friend.close()
                raise
            finally:
                await self.resume_scan()
        self.friend.change(payload)
        self.friend_user = session

    def forget_friend(self, session):
        """The runtime is gone: say "not here" instead of repeating the last mood."""
        if self.friend_user is session:
            self.friend_user = None
            if self.friend.active:
                self.friend.change(bytes([1, 0xFF]))

    def status(self):
        return {'scanner_running':self.scanning, 'scan_subscribers':len(self.subscribers),
                'connections':len(self.owners), 'beacon_requested':bool(self.beacon_users),
                'beacon_allowed':self.beacon_allowed(), 'beacon_active':self.beacon.active,
                'scan_fault':self.scan_fault, 'beacon_fault':self.beacon_fault, 'gatt_fault':self.gatt_fault,
                'friend_active':bool(self.friend and self.friend.active), 'friend_fault':self.friend_fault}

    def disconnected(self, session, client):
        if session.client is client:
            session.connected = False
            session.send({'event':'disconnected'})

    async def disconnect(self, session):
        address = session.address
        client, session.client = session.client, None
        session.connected = False
        if session.address and self.owners.get(session.address) is session:
            del self.owners[session.address]
        session.address = None
        if client:
            try:
                await self.bounded(client.disconnect())
            except Exception as exc:
                self.gatt_fault = str(exc)
                if address:
                    self.cooldowns[address] = float('inf')
                raise

    async def request(self, session, req):
        op = req.get('op')
        # Inspecting status should not wait behind a device connection timeout.
        if op == 'status':
            return self.status()
        async with self.lock:
            if session.closed:
                raise RuntimeError('Requesting client disconnected')
            if op == 'scan_start':
                self.subscribers.add(session)
                try:
                    await self.reconcile_scan()
                except BaseException:
                    self.subscribers.discard(session)
                    raise
                return True
            if op == 'scan_stop':
                self.subscribers.discard(session)
                await self.reconcile_scan()
                return True
            if op in ('beacon_acquire','beacon_release'):
                (self.beacon_users.add if op == 'beacon_acquire' else self.beacon_users.discard)(session)
                await self.reconcile_beacon()
                return self.status()
            if op == 'friend':
                payload = bytes.fromhex(req['data'])
                if len(payload) != 2:
                    raise ValueError('Friend data must be two bytes')
                await self.set_friend(session, payload)
                return True
            if op == 'connect':
                address = str(req['address']).lower()
                if session.client:
                    raise ValueError('This session already owns a connection')
                if address in self.owners:
                    raise ValueError('Device already owned by another client')
                if time.monotonic() < self.cooldowns.get(address,0):
                    raise RuntimeError('Device connection cooldown active')
                record = self.devices.get(address)
                if record is None or time.monotonic()-record[1] > 60:
                    raise ValueError('Device must first be observed by the shared scanner')
                if self.scan_fault or self.gatt_fault:
                    raise RuntimeError('Adapter scanner/GATT fault; connections suspended')
                await self.stop_scan()
                client = self.client_factory(record[0], disconnected_callback=lambda c:self.disconnected(session,c))
                session.client, session.address = client, address
                self.owners[address] = session
                try:
                    await self.bounded(client.connect(), 18)
                    if not client.is_connected:
                        raise RuntimeError('Device disconnected during connection')
                    session.connected = True
                    return {'services':[str(service.uuid) for service in client.services]}
                except BaseException:
                    self.cooldowns[address] = time.monotonic()+30
                    try:
                        await self.disconnect(session)
                    except Exception:
                        LOG.exception('failed connection cleanup')
                    raise
                finally:
                    await self.resume_scan()
            if op == 'disconnect':
                await self.disconnect(session)
                return True
            client = session.client
            if client is None or not session.connected:
                raise ValueError('Session has no connected device')
            uuid = str(req['uuid']).lower()
            if op == 'read':
                return bytes(await self.bounded(client.read_gatt_char(uuid))).hex()
            if op == 'write':
                data = bytes.fromhex(req['data'])
                if len(data) > 4096:
                    raise ValueError('Oversized GATT write')
                await self.bounded(client.write_gatt_char(uuid, data, response=bool(req.get('response',False))))
                return True
            if op == 'notify':
                def notify(sender, data):
                    session.send({'event':'notification','uuid':uuid,'data':bytes(data).hex()})
                await self.bounded(client.start_notify(uuid, notify))
                return True
            raise ValueError('Unknown operation')

    async def cleanup(self, session):
        async with self.lock:
            self.subscribers.discard(session)
            self.beacon_users.discard(session)
            self.forget_friend(session)
            try:
                await self.disconnect(session)
            except Exception:
                LOG.exception('GATT session cleanup failed')
            await self.resume_scan()
            try:
                await self.reconcile_beacon()
            except Exception:
                LOG.exception('beacon cleanup failed')
            self.sessions.discard(session)

    async def serve(self, reader, writer):
        session = Session(self, writer)
        self.sessions.add(session)
        sender = asyncio.create_task(session.write())
        worker = asyncio.create_task(session.work())
        try:
            while line := await reader.readline():
                obj = json.loads(line)
                if not isinstance(obj,dict) or not isinstance(obj.get('id'),int):
                    raise ValueError('Invalid request')
                session.requests.put_nowait(obj)
        except (OSError, ValueError, asyncio.QueueFull):
            pass
        finally:
            session.closed = True
            # Wake an idle worker, but let an in-flight BlueZ operation finish so
            # cancellation cannot leave a half-started scanner behind.
            try:
                session.requests.put_nowait(None)
            except asyncio.QueueFull:
                pass
            try:
                await asyncio.wait_for(asyncio.shield(worker), 55)
            except asyncio.TimeoutError:
                worker.cancel()
            await asyncio.gather(worker,return_exceptions=True)
            await self.cleanup(session)
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass


class Session:
    def __init__(self, broker, writer):
        self.broker, self.writer = broker, writer
        self.output = asyncio.Queue(maxsize=256)
        self.requests = asyncio.Queue(maxsize=32)
        self.client, self.address = None, None
        self.connected, self.closed = False, False

    def send(self, message, disposable=False):
        if self.closed:
            return
        try:
            self.output.put_nowait(message)
        except asyncio.QueueFull:
            if not disposable:
                # Never silently lose gear notifications or command responses.
                self.writer.close()

    async def write(self):
        try:
            while True:
                message = await self.output.get()
                self.writer.write((json.dumps(message)+'\n').encode())
                await self.writer.drain()
        except (OSError, ConnectionError):
            self.writer.close()

    async def work(self):
        while not self.closed:
            req = await self.requests.get()
            if req is None or self.closed:
                break
            try:
                result = await self.broker.request(self,req)
                self.send({'id':req['id'],'ok':True,'result':result})
            except Exception as exc:
                self.send({'id':req['id'],'ok':False,'error':str(exc)})


async def main():
    from bleak import BleakScanner, BleakClient
    from beacon_backend import Beacon, FriendBeacon
    # Match hci0 used by the beacon on the known single-controller CollarPet.
    broker = Broker(lambda **kw: BleakScanner(adapter='hci0', **kw), BleakClient, Beacon(), friend=FriendBeacon())
    path = Path(SOCKET)
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    import fcntl
    owner_lock = (path.parent / 'owner.lock').open('a')
    fcntl.flock(owner_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if path.exists():
        path.unlink()
    done = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT,signal.SIGTERM):
        loop.add_signal_handler(sig,done.set)
    server = await asyncio.start_unix_server(broker.serve,path=path,limit=131072)
    path.chmod(0o600)
    LOG.info('Shared BLE service listening on %s',path)
    async with server:
        await done.wait()
    for session in tuple(broker.sessions):
        session.writer.close()
    # Give bounded teardown time. systemd supplies an outer stop timeout.
    deadline = loop.time()+60
    while broker.sessions and loop.time()<deadline:
        await asyncio.sleep(.05)
    broker.beacon.close()
    broker.friend.close()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())

