"""Read-only PCAPNG discovery replay (no network transmission).

Replays UDP DNS-SD PTR and SAP advertisements through production parsers.
PCM samples are decoded only after an explicit-source supported AES67 announcement.
Does not guess PCM from arbitrary payloads or proprietary Dante traffic.
Supports enhanced packet blocks with Ethernet, VLAN, raw IPv4 or NULL loopback.
Bounded scan: 256 MiB file, 16 MiB per block. No stored packet payloads.
"""
import os
import math
import socket
import struct
from collections import Counter
from audio_discovery import parse_sap, SAP_GROUPS
from dante_discovery import SERVICES, parse_response
from audio_meter import Meter

MAX_FILE = 256*1024*1024
MAX_BLOCK = 16*1024*1024

def packets(path):
    if os.path.getsize(path) > MAX_FILE:
        raise ValueError('Capture exceeds 256 MiB; save a smaller capture.')
    endian = None
    links = []
    with open(path,'rb') as f:
        while True:
            header = f.read(8)
            if not header:
                return
            if len(header)!=8:
                raise ValueError('Truncated PCAPNG header')
            if header[:4] == b'\x0a\x0d\x0d\x0a':
                bom = f.read(4)
                if bom == b'\x4d\x3c\x2b\x1a':
                    endian = '<'
                elif bom == b'\x1a\x2b\x3c\x4d':
                    endian = '>'
                else:
                    raise ValueError('Not a supported PCAPNG section')
                size = struct.unpack(endian+'I',header[4:])[0]
                if not 28<=size<=MAX_BLOCK or size%4:
                    raise ValueError('Invalid section size')
                body = bom+f.read(size-12)
                links = []
                typ = 0x0a0d0d0a
            else:
                if endian is None:
                    raise ValueError('Expected a PCAPNG section header')
                typ,size = struct.unpack(endian+'II',header)
                if not 12<=size<=MAX_BLOCK or size%4:
                    raise ValueError('Invalid PCAPNG block size')
                body = f.read(size-8)
            if len(body)!=size-8 or struct.unpack_from(endian+'I',body,len(body)-4)[0]!=size:
                raise ValueError('Truncated or mismatched PCAPNG block')
            if typ==1:
                if len(body)<12:
                    raise ValueError('Short interface block')
                links.append(struct.unpack_from(endian+'H',body)[0])
            elif typ==6:
                if len(body)<24:
                    raise ValueError('Short packet block')
                idx,hi,lo,cap,original = struct.unpack_from(endian+'5I',body)
                if idx>=len(links) or cap>len(body)-24 or cap>original:
                    raise ValueError('Invalid packet metadata')
                yield links[idx], body[20:20+cap]

def udp_ipv4(link, packet):
    p=packet
    if link==1:
        if len(p)<14:return
        proto=int.from_bytes(p[12:14],'big');off=14
        while proto in (0x8100,0x88a8):
            if len(p)<off+4:return
            proto=int.from_bytes(p[off+2:off+4],'big');off+=4
        if proto!=0x0800:return
        p=p[off:]
    elif link in (0,108):
        if p[:4] not in (b'\x02\0\0\0', b'\0\0\0\x02'):return
        p=p[4:]
    elif link not in (101,228):
        return
    if len(p)<20 or p[0]>>4!=4 or p[9]!=17:return
    off=(p[0]&15)*4;total=int.from_bytes(p[2:4],'big')
    if off<20 or total>len(p) or total<off+8 or int.from_bytes(p[6:8],'big')&0x3fff:return
    sp,dp,length,_=struct.unpack_from('!4H',p,off)
    if length<8 or length>total-off:return
    return (socket.inet_ntoa(p[12:16]),socket.inet_ntoa(p[16:20]),sp,dp,p[off+8:off+length])

def scan_capture(path):
    counts=Counter(); ports=Counter(); services=set(); announced=set()
    active={}; meters={}; ambiguous=set(); attempts=Counter(); max_streams=16; max_packets=50000
    for link,packet in packets(path):
        counts['packets']+=1
        item=udp_ipv4(link,packet)
        if not item:continue
        counts['udp_ipv4']+=1
        src,dst,sp,dp,payload=item
        ports[dp]+=1
        if sp==5353 and len(payload)>=12:
            counts['mdns_responses_or_queries']+=1
            for service in SERVICES:
                try:
                    found=parse_response(payload,int.from_bytes(payload[:2],'big'),service,'capture',src)
                except (ValueError,struct.error):
                    continue
                for row in found:
                    if row.ttl:
                        services.add((row.instance,row.service))
                    # Archive reports observations, not current presence.
        if dp==9875 and dst in SAP_GROUPS:
            counts['sap_packets']+=1
            try:
                a=parse_sap(payload)
                if a.deleted:
                    active.pop(a.key,None)
                else:
                    s=a.stream
                    announced.add((s.name,s.bits,s.channels,s.rate))
                    if not a.source_hint:
                        key=(s.source,s.group,s.port,s.pt)
                        prev=active.get(a.key)
                        if prev is not None and prev!=s:
                            ambiguous.add((prev.source,prev.group,prev.port,prev.pt))
                        if len(meters)<max_streams or key in meters:
                            if key in meters and meters[key].stream!=s:
                                ambiguous.add(key)
                            elif key not in meters:
                                meters[key]=Meter(s)
                            if len(active)<256 or a.key in active:
                                active[a.key]=s
                    else:
                        active.pop(a.key,None)
            except (ValueError,UnicodeError,OverflowError,IndexError):
                counts['unsupported_sap']+=1
            continue
        if len(payload)<12 or payload[0]>>6!=2:
            continue
        key=(src,dst,dp,payload[1]&127)
        meter=meters.get(key)
        if meter is None or key in ambiguous or meter.stream not in active.values():
            continue
        if attempts[key]>=max_packets:
            continue
        attempts[key]+=1
        # Capture aggregate only: no wall-clock live-state or timing claims.
        meter.feed(payload,src,now=0.)
    measured=[]
    for key,meter in meters.items():
        if key in ambiguous:
            continue
        data=meter.sample(now=0.)
        if not data['channels']:
            continue
        def finite(v):return v if math.isfinite(v) else None
        measured.append({'name':meter.stream.name,'packets':data['packets'],'sequence_gaps':data['gaps'],
                         'rejected':data['rejected'],'packet_limit_reached':attempts[key]>=max_packets,
                         'channels':[{'channel':i+1,'peak_dbfs':finite(p),'rms_dbfs':finite(r),
                                      'digital_silence':p==-math.inf,'clipped_samples':c}
                                     for i,(p,r,h,c) in enumerate(data['channels'])]})
    return {'packets':counts['packets'],'udp_ipv4':counts['udp_ipv4'],
            'mdns_packets':counts['mdns_responses_or_queries'],'sap_packets':counts['sap_packets'],
            'unsupported_sap':counts['unsupported_sap'],
            'dante_services':[{'name':n,'service':s} for n,s in sorted(services)],
            'aes67_announcements':[{'name':n,'bits':b,'channels':c,'rate':r} for n,b,c,r in sorted(announced)],
            'top_udp_destination_ports':ports.most_common(10),
            'recorded_pcm':measured,'ambiguous_flows':len(ambiguous),
            'meter_status':('Archived PCM decoded using explicit advertised format; not live or verified Q8 source.'
                            if measured else 'No verified PCM decoding from this capture. Announcements alone are not audio measurements.')}
