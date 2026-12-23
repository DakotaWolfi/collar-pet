#!/usr/bin/env python3
"""iLEDColor 48x12 RGB panel support for CollarPet V2."""
from __future__ import annotations
import asyncio
import colorsys
import math
import os
import struct
from typing import Callable, Optional
from PIL import Image

WRITE_CONTROL="0000a951-0000-1000-8000-00805f9b34fb"
WRITE_BULK="0000a952-0000-1000-8000-00805f9b34fb"
NOTIFY="0000a953-0000-1000-8000-00805f9b34fb"
CMD_FRAGMENT=0x00
CMD_COMPLETE=0x01
CMD_TEMP_PROGRAM=0x06
CMD_BRIGHTNESS=0x09
CMD_SCREEN=0x0A

FONT={
" ":("00000","00000","00000","00000","00000","00000","00000"),
"A":("01110","10001","10001","11111","10001","10001","10001"),
"B":("11110","10001","10001","11110","10001","10001","11110"),
"C":("01111","10000","10000","10000","10000","10000","01111"),
"D":("11110","10001","10001","10001","10001","10001","11110"),
"E":("11111","10000","10000","11110","10000","10000","11111"),
"F":("11111","10000","10000","11110","10000","10000","10000"),
"G":("01111","10000","10000","10111","10001","10001","01111"),
"H":("10001","10001","10001","11111","10001","10001","10001"),
"I":("11111","00100","00100","00100","00100","00100","11111"),
"J":("00111","00010","00010","00010","10010","10010","01100"),
"K":("10001","10010","10100","11000","10100","10010","10001"),
"L":("10000","10000","10000","10000","10000","10000","11111"),
"M":("10001","11011","10101","10101","10001","10001","10001"),
"N":("10001","11001","10101","10011","10001","10001","10001"),
"O":("01110","10001","10001","10001","10001","10001","01110"),
"P":("11110","10001","10001","11110","10000","10000","10000"),
"Q":("01110","10001","10001","10001","10101","10010","01101"),
"R":("11110","10001","10001","11110","10100","10010","10001"),
"S":("01111","10000","10000","01110","00001","00001","11110"),
"T":("11111","00100","00100","00100","00100","00100","00100"),
"U":("10001","10001","10001","10001","10001","10001","01110"),
"V":("10001","10001","10001","10001","10001","01010","00100"),
"W":("10001","10001","10001","10101","10101","11011","10001"),
"X":("10001","10001","01010","00100","01010","10001","10001"),
"Y":("10001","10001","01010","00100","00100","00100","00100"),
"Z":("11111","00001","00010","00100","01000","10000","11111"),
"0":("01110","10001","10011","10101","11001","10001","01110"),
"1":("00100","01100","00100","00100","00100","00100","01110"),
"2":("01110","10001","00001","00010","00100","01000","11111"),
"3":("11110","00001","00001","01110","00001","00001","11110"),
"4":("00010","00110","01010","10010","11111","00010","00010"),
"5":("11111","10000","10000","11110","00001","00001","11110"),
"6":("01110","10000","10000","11110","10001","10001","01110"),
"7":("11111","00001","00010","00100","01000","01000","01000"),
"8":("01110","10001","10001","01110","10001","10001","01110"),
"9":("01110","10001","10001","01111","00001","00001","01110"),
"-":("00000","00000","00000","11111","00000","00000","00000"),
":":("00000","00100","00100","00000","00100","00100","00000"),
"%":("11001","11010","00100","01000","10110","00110","00000"),
"?":("01110","10001","00001","00010","00100","00000","00100"),
"!":("00100","00100","00100","00100","00100","00000","00100"),
".":("00000","00000","00000","00000","00000","00110","00110"),
"/":("00001","00010","00010","00100","01000","01000","10000"),
"+":("00000","00100","00100","11111","00100","00100","00000"),
"*":("00000","10101","01110","11111","01110","10101","00000"),
}

def _shared_ble_enabled():
    marker=os.path.isfile("/etc/collarpet/ble-broker.enabled") or os.path.isfile("/run/collarpet-ble-trial.enabled")
    return marker and os.path.exists("/run/collarpet-ble/broker.sock")

def _load_ble():
    if _shared_ble_enabled():
        from collarpet_ble_client import BleakClient
        return BleakClient
    from bleak import BleakClient
    return BleakClient

def build_frame(cmd:int,data:bytes)->bytes:
    dl=len(data)+2
    body=bytes([0x54,cmd,(dl>>8)&255,dl&255])+data
    ck=sum(body)&0xffff
    return body+bytes([(ck>>8)&255,ck&255])

def crc32c(data:bytes)->int:
    crc=0xffffffff
    for b in data:
        crc^=b
        for _ in range(8):crc=(crc>>1)^(0x82f63b78 if crc&1 else 0)
    return crc^0xffffffff

def pack_program(part:bytes):
    pid=crc32c(part)
    return struct.pack(">I",pid)+b"\x01\x00\x00\x00"+struct.pack(">IIII",0,0,0,0)+part,pid

def pack_partition(width,height,ptype,total_frames,residence,luminance,content):
    hdr=struct.pack(">HHHH",0,0,width,height)+b"\x00\x00\x00"+bytes([ptype])+struct.pack(">H",total_frames)
    hdr+=bytes([0,0,residence,0,luminance])+b"\x00\x00\x00"
    return hdr+content

def parse_notification(raw:bytes):
    raw=bytes(raw)
    if len(raw)<6 or raw[0]!=0x54:return ("bad",raw)
    cmd=raw[1];dl=(raw[2]<<8)|raw[3]
    if cmd==CMD_FRAGMENT and dl==5 and len(raw)==11:return ("fragment",int.from_bytes(raw[4:8],"big"),raw[8])
    if dl<2 or len(raw)!=4+dl:return ("bad",raw)
    return ("ack",cmd,bytes(raw[4:4+dl-2]))

def _mix(a,b,t):
    return tuple(max(0,min(255,int(round(a[i]+(b[i]-a[i])*t)))) for i in range(3))

def text_width(text):return max(0,len(str(text).upper())*6-1)

def _glyph(ch):return FONT.get(ch,FONT["?"])

def draw_pixel_text(image,text,y=2,x=None,colors=((255,255,255),(255,255,255)),phase=0):
    text=str(text).upper();w=text_width(text)
    if x is None:x=(image.width-w)//2
    c0,c1=colors
    for ci,ch in enumerate(text):
        gx=x+ci*6;rows=_glyph(ch)
        for py,row in enumerate(rows):
            yy=y+py
            if yy<0 or yy>=image.height:continue
            for px,on in enumerate(row):
                if on!="1":continue
                xx=gx+px
                if xx<0 or xx>=image.width:continue
                t=((xx+phase*5)%max(1,image.width-1))/max(1,image.width-1)
                image.putpixel((xx,yy),_mix(c0,c1,t))
    return image

class IledColorPanel:
    def __init__(self,address,width=48,height=12,color_type=3,rotation=0,brightness=25,chunk_size=180,logger:Optional[Callable[[str],None]]=None):
        self.address=address;self.width=width;self.height=height;self.color_type=color_type;self.rotation=rotation%4
        self.brightness=max(1,min(100,int(brightness)));self.chunk_size=max(1,min(492,int(chunk_size)))
        self.log=logger or (lambda _msg:None);self.client=None;self._q=asyncio.Queue()

    @property
    def connected(self):return bool(self.client is not None and getattr(self.client,"is_connected",False))

    async def connect(self):
        BleakClient=_load_ble();self.log("BLE connect "+self.address);self.client=BleakClient(self.address)
        await self.client.connect();self.log("BLE connected; notifications")
        await self.client.start_notify(NOTIFY,self._notify);await asyncio.sleep(.2)
        await self.set_brightness(self.brightness);await self.screen_on(True);self.log("ready "+self.address)

    async def disconnect(self):
        client,self.client=self.client,None
        if client is not None:
            try:await client.disconnect()
            except Exception:pass

    def _notify(self,_sender,data):self._q.put_nowait(parse_notification(data))

    async def _wait(self,kind,cmd=None,wrap=None,timeout=4.0):
        while True:
            msg=await asyncio.wait_for(self._q.get(),timeout)
            if kind=="ack" and msg[0]=="ack" and (cmd is None or msg[1]==cmd):return msg
            if kind=="fragment" and msg[0]=="fragment" and (wrap is None or msg[1]==wrap):return msg

    async def set_brightness(self,percent):
        self.brightness=max(1,min(100,int(percent)))
        await self.client.write_gatt_char(WRITE_CONTROL,build_frame(CMD_BRIGHTNESS,bytes([self.brightness])),response=False)

    async def screen_on(self,on=True):
        await self.client.write_gatt_char(WRITE_CONTROL,build_frame(CMD_SCREEN,b"\x01" if on else b"\x00"),response=False)

    def _pack_image(self,image):
        image=image.convert("RGB")
        if self.rotation:image=image.rotate(self.rotation*90,expand=True)
        if image.size!=(self.width,self.height):image=image.resize((self.width,self.height))
        out=bytearray()
        for y in range(image.height):
            for x in range(image.width):
                r,g,b=image.getpixel((x,y))
                if self.color_type==3:out+=bytes((r,g,b))
                elif self.color_type==4:out+=bytes(((r&0xf8)|(g>>5),((g&0x1c)<<3)|(b>>3)))
                elif self.color_type==5:out+=bytes(((r&0xe0)|((g&0xe0)>>3)|((b&0xc0)>>6),))
                else:raise RuntimeError("Unsupported iLEDColor pixel format "+str(self.color_type))
        return bytes(out)

    async def _upload_program(self,program,pid):
        await self.client.write_gatt_char(WRITE_CONTROL,build_frame(CMD_TEMP_PROGRAM,struct.pack(">II",pid,len(program))+b"\x00\x00\x00"),response=False)
        reply=await self._wait("ack",CMD_TEMP_PROGRAM);status=reply[2][0] if reply[2] else 0xff
        if status==2:raise RuntimeError("panel storage full (status 2)")
        if status not in (1,3):raise RuntimeError("announce rejected status "+str(status))
        if status==3:return
        offset=0;wrap=0
        while offset<len(program):
            chunk=program[offset:offset+self.chunk_size];payload=wrap.to_bytes(4,"big")+len(chunk).to_bytes(2,"big")+chunk
            await self.client.write_gatt_char(WRITE_BULK,build_frame(CMD_FRAGMENT,payload),response=False)
            ack=await self._wait("fragment",wrap=wrap)
            if ack[2]!=1:raise RuntimeError("fragment rejected status "+str(ack[2]))
            offset+=len(chunk);wrap+=1
        await self.client.write_gatt_char(WRITE_BULK,build_frame(CMD_COMPLETE,b"\x01"),response=False)
        reply=await self._wait("ack",CMD_COMPLETE)
        if not reply[2] or reply[2][0]!=1:raise RuntimeError("program completion rejected")

    async def show_image(self,image,brightness=None):
        lum=self.brightness if brightness is None else max(1,min(100,int(brightness)))
        part=pack_partition(self.width,self.height,1,1,5,lum,self._pack_image(image))
        program,pid=pack_program(part);await self._upload_program(program,pid)

    async def show_animation(self,images,residence=2,brightness=None):
        images=list(images)
        if not images:return
        if len(images)==1:
            await self.show_image(images[0],brightness);return
        lum=self.brightness if brightness is None else max(1,min(100,int(brightness)))
        content=bytearray()
        for image in images:content+=self._pack_image(image)+b"\x00\x01"
        part=pack_partition(self.width,self.height,2,len(images),max(1,min(255,int(residence))),lum,bytes(content))
        program,pid=pack_program(part);await self._upload_program(program,pid)

    def text_image(self,text,colors=((255,255,255),(255,255,255)),bg=(0,0,0),y=2,x=None,phase=0):
        return draw_pixel_text(Image.new("RGB",(self.width,self.height),bg),text,y=y,x=x,colors=colors,phase=phase)

    async def show_text(self,text,colors=((255,255,255),(255,255,255)),bg=(0,0,0),brightness=None,phase=0):
        await self.show_image(self.text_image(text,colors,bg,phase=phase),brightness)

    def _draw_music_note(self,image,x,y,color,flip=False):
        # Tiny 3x6 eighth-note-ish glyph. Kept sparse so it never turns into a flash.
        pts=[(1,0),(1,1),(1,2),(1,3),(0,4),(1,4),(2,3)]
        if flip:pts=[(2-px,py) for px,py in pts]
        for px,py in pts:
            xx,yy=x+px,y+py
            if 0<=xx<image.width and 0<=yy<image.height:image.putpixel((xx,yy),color)

    async def slide_text(self,old_text,new_text,old_colors,new_colors,old_bg=(0,0,0),new_bg=(0,0,0),brightness=None):
        # IMPORTANT: immediate type-2 programs loop forever. The V2 build used one
        # for transitions, which made the slide repeat rapidly. V3 deliberately
        # uploads a few static frames once, then leaves the final frame displayed.
        for off in (0,2,4,6,8,10,12):
            image=Image.new("RGB",(self.width,self.height),new_bg)
            draw_pixel_text(image,old_text,y=2-off,colors=old_colors,phase=0)
            draw_pixel_text(image,new_text,y=14-off,colors=new_colors,phase=0)
            await self.show_image(image,brightness)
            await asyncio.sleep(0.085)
        await self.show_text(new_text,colors=new_colors,bg=new_bg,brightness=brightness,phase=0)


    def _scale_rgb(self,c,f):
        return tuple(max(0,min(255,int(round(v*f)))) for v in c)

    def _put(self,image,x,y,color):
        if 0<=x<image.width and 0<=y<image.height:image.putpixel((x,y),color)

    def _draw_corner_spark(self,image,frame,color):
        path=((0,0),(1,0),(2,0),(2,1),(2,2),(1,2),(0,2),(0,1))
        x,y=path[frame%len(path)]
        self._put(image,x,y,self._scale_rgb(color,0.65))
        self._put(image,self.width-1-x,self.height-1-y,self._scale_rgb(color,0.32))

    def _draw_tiny_heart(self,image,x,y,color,phase=0):
        rows=("0110","1111","1111","0110","0010")
        f=(0.76,0.90,1.00,0.86)[phase%4]
        c=self._scale_rgb(color,f)
        for py,row in enumerate(rows):
            for px,on in enumerate(row):
                if on=="1":self._put(image,x+px,y+py,c)


    async def show_heart_rate_test(self,bpm,colors=((220,20,90),(255,30,20)),bg=(12,0,3),brightness=None):
        q=max(0,int(round(float(bpm))));label=f"{q:03d}";frames=[]
        for i,level in enumerate((0.88,1.00,0.92,0.97)):
            image=Image.new("RGB",(self.width,self.height),bg)
            self._draw_tiny_heart(image,1,3,colors[0],i)
            draw_pixel_text(image,label,y=2,x=10,colors=(self._scale_rgb(colors[0],level),self._scale_rgb(colors[1],level)),phase=0)
            frames.append(image)
        await self.show_animation(frames,residence=14,brightness=brightness)

    @staticmethod
    def _hue_shift(rgb,degrees):
        r,g,b=(max(0,min(255,int(v)))/255.0 for v in rgb)
        h,s,v=colorsys.rgb_to_hsv(r,g,b)
        if s<0.001:return tuple(int(round(x*255)) for x in (r,g,b))
        h=(h+float(degrees)/360.0)%1.0
        rr,gg,bb=colorsys.hsv_to_rgb(h,s,v)
        return (int(round(rr*255)),int(round(gg*255)),int(round(bb*255)))

    @staticmethod
    def _triangle_phase(seconds,period):
        if period<=0:return 0.0
        p=(seconds/period)%1.0
        if p<0.25:return p*4.0
        if p<0.75:return 2.0-p*4.0
        return p*4.0-4.0

    @staticmethod
    def _shade(rgb,factor):
        return tuple(max(0,min(255,int(round(v*factor)))) for v in rgb)

    @staticmethod
    def _draw_bitmap(image,bitmap,x,y,color):
        for py,row in enumerate(bitmap):
            yy=y+py
            if yy<0 or yy>=image.height:continue
            for px,on in enumerate(row):
                xx=x+px
                if on=="1" and 0<=xx<image.width:image.putpixel((xx,yy),color)

    @staticmethod
    def _draw_text_wave(image,text,color,x,y=2,phase=0.0,amplitude=1,clip=None):
        if clip is None:clip=(0,0,image.width,image.height)
        x0,y0,x1,y1=clip;amp=max(0,min(2,int(amplitude)))
        for ci,ch in enumerate(str(text).upper()):
            rows=_glyph(ch);gx=x+ci*6;yo=round(math.sin((ci*0.85)+phase)*amp) if amp else 0
            for py,row in enumerate(rows):
                yy=y+yo+py
                if yy<y0 or yy>=y1 or yy<0 or yy>=image.height:continue
                for px,on in enumerate(row):
                    xx=gx+px
                    if on=="1" and x0<=xx<x1 and 0<=xx<image.width:image.putpixel((xx,yy),color)

    async def show_type0_animation(self,images,residence=10,brightness=None):
        """Multi-frame raster path verified on the 48x12 firmware: TYPE-0, no u16 suffix."""
        images=list(images)
        if not images:return
        if len(images)==1:
            await self.show_image(images[0],brightness);return
        lum=self.brightness if brightness is None else max(1,min(100,int(brightness)))
        content=bytearray()
        for image in images:content+=self._pack_image(image)
        part=pack_partition(self.width,self.height,0,len(images),max(1,min(255,int(residence))),lum,bytes(content))
        program,pid=pack_program(part)
        self.log(f"TYPE0 animation frames={len(images)} residence={residence}")
        await self._upload_program(program,pid)

    async def show_status_alive(self,text,colors=((0,136,255),(0,136,255)),bg=(0,8,4),heart=False,brightness=None,
                                animate=True,fg_range=10,fg_cycle=2,bg_range=3,bg_cycle=4,frame_ms=200):
        """Fixed text; only foreground/background hue drift. No heart-rate overlay."""
        fg=tuple(colors[0]);bg=tuple(bg)
        if not animate or (float(fg_range)<=0 and float(bg_range)<=0):
            image=Image.new("RGB",(self.width,self.height),bg)
            draw_pixel_text(image,text,y=2,colors=(fg,fg),phase=0)
            await self.show_image(image,brightness);return
        residence=max(1,min(255,int(round(float(frame_ms)/20.0))))
        actual=residence*0.020
        loop=max(0.4,float(fg_cycle),float(bg_cycle))
        frames=max(2,min(32,int(round(loop/actual))))
        out=[]
        for i in range(frames):
            t=i*actual
            fgc=self._hue_shift(fg,float(fg_range)*self._triangle_phase(t,float(fg_cycle)))
            bgc=self._hue_shift(bg,float(bg_range)*self._triangle_phase(t,float(bg_cycle)))
            image=Image.new("RGB",(self.width,self.height),bgc)
            draw_pixel_text(image,text,y=2,colors=(fgc,fgc),phase=0)
            out.append(image)
        await self.show_type0_animation(out,residence=residence,brightness=brightness)

    async def show_song_marquee(self,text,colors=((0,136,255),(0,136,255)),bg=(0,8,4),brightness=None,
                                notes=True,wave=True,note_color=(0,90,112),
                                fg_range=10,fg_cycle=2,bg_range=3,bg_cycle=4,
                                frame_ms=160,scroll_step=2,edge_hold=4,
                                note_step=1,note_brightness=28,wave_amp=1,wave_cycle=3):
        """Host-generated TYPE-0 marquee. Optional opposite-moving background notes and curved baseline."""
        text=str(text).upper().strip() or "MUSIC";fg=tuple(colors[0]);bg=tuple(bg);note_color=tuple(note_color)
        residence=max(1,min(255,int(round(float(frame_ms)/20.0))));actual=residence*0.020
        scroll_step=max(1,min(8,int(scroll_step)));edge_hold=max(0,min(20,int(edge_hold)))
        note_step=max(1,min(4,int(note_step)));note_brightness=max(0.0,min(1.0,float(note_brightness)/100.0))
        wave_amp=max(0,min(2,int(wave_amp)));wave_cycle=max(0.4,float(wave_cycle))
        clip=(1,0,self.width-1,self.height);tw=text_width(text)
        if tw<=clip[2]-clip[0]:
            base_x=clip[0]+((clip[2]-clip[0])-tw)//2
            # Still text can still breathe/curve; generate one 4s-ish loop.
            count=max(2,min(24,int(round(max(float(fg_cycle),float(bg_cycle),wave_cycle)/actual))))
            xs=[base_x]*count
        else:
            # Pan only between the beginning and end of the title.
            # Start with the FIRST letter visible at the left edge and stop
            # as soon as the LAST letter is visible at the right edge.
            # There is no reason to scroll the whole title out of frame.
            x_right=clip[0];x_left=clip[2]-tw
            forward=list(range(x_right,x_left-1,-scroll_step))
            if not forward or forward[-1]!=x_left:forward.append(x_left)
            xs=[forward[0]]*edge_hold+forward+[forward[-1]]*edge_hold+list(reversed(forward[1:-1]))
            if len(xs)>64:
                xs=[xs[round(i*(len(xs)-1)/63)] for i in range(64)]
        note_bitmap=("00110","00101","00100","00100","11100","11100","11000")
        note_span=self.width+10;out=[]
        for i,x in enumerate(xs):
            t=i*actual
            fgc=self._hue_shift(fg,float(fg_range)*self._triangle_phase(t,float(fg_cycle)))
            bgc=self._hue_shift(bg,float(bg_range)*self._triangle_phase(t,float(bg_cycle)))
            image=Image.new("RGB",(self.width,self.height),bgc)
            if notes:
                nc=self._shade(note_color,note_brightness)
                nx1=((i*note_step)-5)%note_span-5;nx2=((i*note_step)+self.width//2)%note_span-5
                self._draw_bitmap(image,note_bitmap,nx1,0,nc);self._draw_bitmap(image,note_bitmap,nx2,5,nc)
            if wave:
                self._draw_text_wave(image,text,fgc,x,2,(t/wave_cycle)*2.0*math.pi,wave_amp,clip)
            else:
                draw_pixel_text(image,text,y=2,x=x,colors=(fgc,fgc),phase=0)
            out.append(image)
        await self.show_type0_animation(out,residence=residence,brightness=brightness)



