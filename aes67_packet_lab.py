"""Loopback-only AES67 packet lab. Real UDP/SAP/RTP, synthetic PCM.

No Q8 transport, native Dante, routes, physical adapter, or audible playback.
The normal discovery port and live monitor bank are never used.
"""
import socket
import struct
import threading
import time
from audio_discovery import Discovery, SAP_GROUPS
from audio_meter import Stream
from audio_multiflow import MonitorBank
from audio_rx_status import RxStatus
from offline_audio import pcm_payload

LOOPBACK = '127.0.0.1'
MODES = ('Reference tone', 'Low signal', 'Digital silence', 'Clipping',
         'Packet dropout', 'Disconnect')
FLOWS = 4
CHANNELS = 8
FRAMES = 48
PERIOD = .001


def free_port():
    # Binding the actual receiver is authoritative; a port race fails safely.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(('', 0))
        return probe.getsockname()[1]


def streams_for(port):
    return tuple(Stream(f'239.255.42.{i + 1}', port, LOOPBACK, 98,
                        24 if i % 2 == 0 else 16, CHANNELS,
                        name=f'PACKET TEST {i + 1}', lab_only=True)
                 for i in range(FLOWS))


def announcement(stream, index, deleted=False):
    if not stream.lab_only:
        raise ValueError('Only lab streams may be announced here.')
    text = (f'v=0\r\no=- {index+1} 1 IN IP4 {LOOPBACK}\r\n'
            f's={stream.name}\r\nc=IN IP4 {stream.group}/0\r\nt=0 0\r\n'
            f'm=audio {stream.port} RTP/AVP {stream.pt}\r\n'
            f'a=rtpmap:{stream.pt} L{stream.bits}/48000/{stream.channels}\r\n'
            f'a=source-filter:incl IN IP4 {stream.group} {LOOPBACK}\r\n'
            'a=ptime:1\r\n')
    return (struct.pack('!BBH', 0x24 if deleted else 0x20, 0, index + 1)
            + socket.inet_aton(LOOPBACK) + b'application/sdp\0' + text.encode())


def levels_for(index, mode):
    if mode not in MODES:
        raise ValueError('Unknown packet scenario')
    if mode in ('Reference tone', 'Packet dropout'):
        return tuple(-6. - 1.25 * (index * CHANNELS + channel)
                     for channel in range(CHANNELS))
    if mode == 'Low signal':
        return (-70.,) * CHANNELS
    if mode == 'Clipping':
        return (3., 1., -12., -18., -24., -30., -36., -42.)
    return (None,) * CHANNELS


def rtp(stream, index, sequence, timestamp, payload):
    return struct.pack('!BBHII', 0x80, stream.pt, sequence & 65535,
                       timestamp & 0xffffffff, 0x51480000 + index) + payload


class PacketTransmitter:
    """Paced 1 ms packets on four multicast flows with TTL=0 and loopback IF."""
    def __init__(self, streams, sap_port):
        if not 1024 <= sap_port <= 65535 or sap_port == 9875:
            raise ValueError('Choose an isolated discovery port.')
        if not streams or tuple(streams) != streams_for(streams[0].port):
            raise ValueError('Unexpected packet lab streams')
        self.streams = streams
        self.sap_port = sap_port
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.mode = MODES[0]
        self.sent = self.dropped = self.pacing_skips = 0
        self.error = None
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind((LOOPBACK, 0))
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                                 socket.inet_aton(LOOPBACK))
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 0)
            self.thread = threading.Thread(target=self._loop, daemon=True,
                                           name='AES67-local-test')
            self.thread.start()
        except Exception:
            self.sock.close()
            raise

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError('Unknown packet scenario')
        with self.lock:
            self.mode = mode

    def stats(self):
        with self.lock:
            return dict(sent=self.sent, intentional_drops=self.dropped,
                        pacing_skips=self.pacing_skips, error=self.error)

    def _announce(self, deleted=False):
        for i, s in enumerate(self.streams):
            self.sock.sendto(announcement(s, i, deleted), (SAP_GROUPS[0], self.sap_port))

    def _loop(self):
        start = time.monotonic()
        sequence = 0
        next_announce = start
        previous_mode = None
        payloads = ()
        try:
            while not self.stop_event.is_set():
                deadline = start + sequence * PERIOD
                wait = deadline - time.monotonic()
                if wait > 0 and self.stop_event.wait(wait):
                    break
                now = time.monotonic()
                if now - deadline > .020:
                    skipped = int((now - deadline) / PERIOD)
                    sequence += skipped
                    with self.lock:
                        self.pacing_skips += skipped * len(self.streams)
                if now >= next_announce:
                    self._announce()
                    next_announce = now + .5
                with self.lock:
                    mode = self.mode
                if mode != previous_mode:
                    payloads = tuple(pcm_payload(levels_for(i, mode), s.bits)
                                     for i, s in enumerate(self.streams))
                    previous_mode = mode
                if mode == 'Disconnect' or (mode == 'Packet dropout' and sequence % 10 == 4):
                    with self.lock:
                        self.dropped += len(self.streams)
                else:
                    for i, (s, payload) in enumerate(zip(self.streams, payloads)):
                        self.sock.sendto(rtp(s, i, sequence, sequence * FRAMES, payload),
                                         (s.group, s.port))
                    with self.lock:
                        self.sent += len(self.streams)
                sequence += 1
        except OSError as exc:
            with self.lock:
                self.error = str(exc)
        finally:
            try:
                self._announce(deleted=True)
            except OSError:
                pass
            self.sock.close()

    def close(self):
        self.stop_event.set()
        self.thread.join(1)
        if self.thread.is_alive():
            self.sock.close()
            self.thread.join(.5)


class PacketLab:
    """Discover self-originated flows, auto-join and sample the production decoder."""
    def __init__(self):
        self.discovery = self.tx = None
        self.bank = MonitorBank(lab_only=True)
        self.telemetry = {}
        self.closed = False
        try:
            self.discovery = Discovery([LOOPBACK], lab_only=True, port=0)
            self.streams = streams_for(free_port())
            self.tx = PacketTransmitter(self.streams, self.discovery.port)
        except Exception:
            self.close()
            raise

    def sample(self, mode=MODES[0]):
        if self.closed:
            raise RuntimeError('Packet lab is closed.')
        self.tx.set_mode(mode)
        # Only the exact four self-generated streams may be joined.
        for a, _, idx in self.discovery.snapshot():
            s = a.stream
            if s in self.streams and (s.group, s.port) not in self.bank.flows:
                self.bank.add(s, LOOPBACK, idx)
                self.telemetry[s] = RxStatus(s)
        rows = []
        for s in self.streams:
            meter = self.bank.flows.get((s.group, s.port))
            if not meter:
                rx = RxStatus(s)
                rx.update({'live':False,'packets':0,'gaps':0,'rejected':0,'channels':[]})
                rows.extend(rx.snapshot())
                continue
            rx = self.telemetry[s]
            rx.update(meter.sample(), self.bank.ports[s.port].error)
            rows.extend(rx.snapshot())
        tx = self.tx.stats()
        return {'rows': rows, 'discovered': len(self.telemetry),
                'received': sum(m.packets for m in self.bank.flows.values()),
                'gaps': sum(m.gaps for m in self.bank.flows.values()),
                **tx, 'discovery_error': self.discovery.error}

    def reset_peaks(self):
        for s, rx in self.telemetry.items():
            self.bank.flows[(s.group, s.port)].reset_hold()
            rx.reset_peaks()

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.tx:
            self.tx.close()
        self.bank.close()
        if self.discovery:
            self.discovery.close()
