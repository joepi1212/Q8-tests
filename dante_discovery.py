"""Dependency-free, read-only IPv4 Dante DNS-SD discovery.
Uses standard legacy-unicast mDNS queries from ephemeral adapter-bound sockets;
no routing, configuration, proprietary control messages, or metering claims.
"""
import ipaddress
import secrets
import select
import socket
import struct
import threading
import time
from dataclasses import dataclass

GROUP='224.0.0.251'
SERVICES=('_netaudio-arc._udp.local.','_netaudio-cmc._udp.local.')

def name_bytes(name):
    labels=name.rstrip('.').split('.')
    parts=[x.encode('utf-8') for x in labels]
    if any(not 0<len(x)<=63 for x in parts) or sum(len(x)+1 for x in parts)>254:raise ValueError('Invalid DNS name')
    return b''.join(bytes([len(x)])+x for x in parts)+b'\0'

def read_name(packet,offset):
    labels=[];end=None;visited=set();size=0
    while True:
        if offset>=len(packet) or offset in visited:raise ValueError('Bad DNS name')
        visited.add(offset);n=packet[offset]
        if n==0:return '.'.join(labels)+'.',end if end is not None else offset+1
        if n&0xc0==0xc0:
            if offset+1>=len(packet):raise ValueError('Truncated pointer')
            target=((n&0x3f)<<8)|packet[offset+1]
            if target>=offset:raise ValueError('Forward DNS pointer')
            if end is None:end=offset+2
            offset=target;continue
        if n>63 or offset+1+n>len(packet):raise ValueError('Bad label')
        size+=n+1
        if size>254:raise ValueError('Name too long')
        labels.append(packet[offset+1:offset+1+n].decode('utf-8',errors='replace'));offset+=n+1

def query(service,ident):
    if service not in SERVICES:raise ValueError('Unknown service')
    return struct.pack('!6H',ident,0,1,0,0,0)+name_bytes(service)+struct.pack('!HH',12,1)

@dataclass(frozen=True)
class Service:
    instance:str
    service:str
    adapter:str
    responder:str
    ttl:int


def parse_response(packet,ident,service,adapter,responder):
    if not 12<=len(packet)<=65535:raise ValueError('Bad DNS size')
    xid,flags,qd,an,ns,ar=struct.unpack_from('!6H',packet)
    if xid!=ident or not flags&0x8000 or flags&0x7a0f or qd>16 or an+ns+ar>512:raise ValueError('Not a matching DNS response')
    pos=12
    for _ in range(qd):
        _,pos=read_name(packet,pos);pos+=4
        if pos>len(packet):raise ValueError('Truncated question')
    result=[]
    for _ in range(an+ns+ar):
        owner,pos=read_name(packet,pos)
        if pos+10>len(packet):raise ValueError('Truncated record')
        typ,cls,ttl,n=struct.unpack_from('!HHIH',packet,pos);pos+=10;end=pos+n
        if end>len(packet):raise ValueError('Truncated RDATA')
        if typ==12 and cls&0x7fff==1 and owner.casefold()==service.casefold():
            instance,consumed=read_name(packet,pos)
            if consumed!=end:raise ValueError('Bad PTR length')
            if instance.casefold().endswith('.'+service.casefold()) and len(instance)>len(service)+1:
                result.append(Service(instance[:-(len(service)+1)],service,adapter,responder,min(ttl,4500)))
        pos=end
    return result

class DanteDiscovery:
    def __init__(self,interfaces,interval=15):
        self.interfaces=tuple(interfaces);self.interval=max(10,interval);self.stop_event=threading.Event();self.lock=threading.Lock();self.items={};self.errors={};self.scanned=set();self.last_scan=None
        self.thread=threading.Thread(target=self._loop,daemon=True);self.thread.start()
    def ingest(self,services,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            for s in services:
                key=(s.instance.casefold(),s.service,s.adapter,s.responder)
                if not s.ttl:self.items.pop(key,None)
                else:
                    if len(self.items)>=512 and key not in self.items:self.items.pop(min(self.items,key=lambda k:self.items[k][1]))
                    self.items[key]=(s,now+min(s.ttl,60))
    def snapshot(self):
        now=time.monotonic()
        with self.lock:
            for k,v in list(self.items.items()):
                if v[1]<=now:self.items.pop(k,None)
            return sorted((v[0] for v in self.items.values()),key=lambda s:(s.instance.casefold(),s.adapter,s.service,s.responder)),tuple(sorted(self.scanned)),dict(self.errors),self.last_scan
    def _scan(self):
        sockets={}
        try:
            for ip in self.interfaces:
                if self.stop_event.is_set():break
                s=None
                try:
                    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind((ip,0));s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(ip));s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,1);s.setblocking(False)
                    ids={}
                    for service in SERVICES:
                        ident=secrets.randbelow(65535)+1
                        while ident in ids:ident=secrets.randbelow(65535)+1
                        ids[ident]=service;s.sendto(query(service,ident),(GROUP,5353))
                    sockets[s]=(ip,ids)
                    with self.lock:self.scanned.add(ip);self.errors.pop(ip,None)
                except OSError as e:
                    if s:s.close()
                    with self.lock:self.errors[ip]=str(e)
            deadline=time.monotonic()+3
            while sockets and not self.stop_event.is_set() and time.monotonic()<deadline:
                for s in select.select(list(sockets),[],[],.2)[0]:
                    try:
                        data,addr=s.recvfrom(65535);ip,ids=sockets[s]
                        if len(data)<12 or addr[1]!=5353:continue
                        source=ipaddress.IPv4Address(addr[0])
                        if source.is_multicast or source.is_unspecified or source.is_loopback:continue
                        ident=struct.unpack_from('!H',data)[0]
                        if ident in ids:self.ingest(parse_response(data,ident,ids[ident],ip,addr[0]))
                    except (ValueError,OSError,struct.error):continue
        finally:
            for s in sockets:s.close()
            with self.lock:self.last_scan=time.monotonic()
    def _loop(self):
        while not self.stop_event.is_set():
            self._scan();self.stop_event.wait(self.interval)
    def close(self):self.stop_event.set();self.thread.join(.6)
