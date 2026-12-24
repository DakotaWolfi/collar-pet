"""BlueZ advertisement owned and coordinated by the BLE broker's event loop."""
from dbus_fast import Message, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.constants import BusType, MessageType, PropertyAccess
from dbus_fast.service import ServiceInterface, dbus_property, method

UUID = '8d13f2c0-27d7-4e31-9fd1-c0a1c011a001'
PATH = '/com/collarpet/shared_ble_beacon'


class Advertisement(ServiceInterface):
    def __init__(self, released):
        super().__init__('org.bluez.LEAdvertisement1')
        self.released = released

    @dbus_property(access=PropertyAccess.READ)
    def Type(self) -> 's':
        return 'broadcast'

    @dbus_property(access=PropertyAccess.READ)
    def ServiceData(self) -> 'a{sv}':
        return {UUID: Variant('ay', bytes([3, 0x43, 0x50]))}

    @method()
    def Release(self):
        self.released()


class FriendAdvertisement(ServiceInterface):
    """Mood of the collar for the Print Pet. Separate from the PT35 beacon, which stays as it is."""
    UUID = '8d13f2c0-27d7-4e31-9fd1-c0a1c011a003'

    def __init__(self, released):
        super().__init__('org.bluez.LEAdvertisement1')
        self.released = released
        self.payload = bytes([1, 0xFF])

    @dbus_property(access=PropertyAccess.READ)
    def Type(self) -> 's':
        return 'broadcast'

    @dbus_property(access=PropertyAccess.READ)
    def ServiceData(self) -> 'a{sv}':
        return {self.UUID: Variant('ay', self.payload)}

    @method()
    def Release(self):
        self.released()

    def change(self, payload):
        if payload != self.payload:
            self.payload = payload
            self.emit_properties_changed({'ServiceData': {self.UUID: Variant('ay', payload)}})


class Beacon:
    PATH = PATH

    def interface(self):
        return Advertisement(lambda: setattr(self, 'active', False))

    def __init__(self):
        self.bus = None
        self.path = None
        self.active = False

    async def call(self, **args):
        result = await self.bus.call(Message(destination='org.bluez', **args))
        if result.message_type == MessageType.ERROR:
            raise RuntimeError(result.error_name + ': ' + str(result.body))
        return result.body

    async def start(self):
        if self.active:
            return
        if self.bus is None:
            self.bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
            self.bus.export(self.PATH, self.interface())
        objects = (await self.call(path='/', interface='org.freedesktop.DBus.ObjectManager', member='GetManagedObjects'))[0]
        # Use the same explicit adapter as Bleak's default (hci0), never a second controller.
        adapter = '/org/bluez/hci0'
        interfaces = objects.get(adapter, {})
        if 'org.bluez.LEAdvertisingManager1' not in interfaces or not interfaces.get('org.bluez.Adapter1', {}).get('Powered', Variant('b',False)).value:
            raise RuntimeError('hci0 is not powered or does not support advertising')
        self.path = adapter
        await self.call(path=adapter, interface='org.bluez.LEAdvertisingManager1', member='RegisterAdvertisement', signature='oa{sv}', body=[self.PATH, {}])
        self.active = True

    async def stop(self):
        if self.active:
            try:
                await self.call(path=self.path, interface='org.bluez.LEAdvertisingManager1', member='UnregisterAdvertisement', signature='o', body=[self.PATH])
            finally:
                self.active = False

    def close(self):
        if self.bus:
            self.bus.disconnect()
            self.bus = None
            self.active = False


class FriendBeacon(Beacon):
    PATH = '/com/collarpet/friend_beacon'

    def interface(self):
        self.advertisement = FriendAdvertisement(lambda: setattr(self, 'active', False))
        return self.advertisement

    def change(self, payload):
        self.advertisement.change(payload)
