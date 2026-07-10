"""Serial reader for ZYTO Hand Cradle GSR data."""

from __future__ import annotations

import random
import threading
import time
from collections import deque

import serial
import serial.tools.list_ports

from cradle_parser import CradleStreamParser

CONTACT_LABELS = {
    1: "Contact 1 (left finger)",
    2: "Contact 2",
    3: "Contact 3",
    4: "Contact 4",
    5: "Contact 5 (right finger)",
    6: "Contact 6 (palm)",
}
PRIMARY_GSR_CONTACTS = (1, 5)
BAUD = 19200
HISTORY_SECONDS = 120


def find_ftdi_port(preferred: str | None = None) -> str:
    ports = list(serial.tools.list_ports.comports())
    ftdi = [p for p in ports if p.vid == 0x0403 and p.pid == 0x6001]
    if preferred and preferred in {p.device for p in ports}:
        return preferred
    if ftdi:
        return ftdi[0].device
    if preferred:
        return preferred
    if ports:
        return ports[0].device
    raise RuntimeError("No serial ports found. Is the Hand Cradle plugged in?")


def list_serial_ports() -> list[str]:
    return [p.device for p in serial.tools.list_ports.comports()]


class CradleReader:
  def __init__(self, port: str):
    self.port = port
    self.parser = CradleStreamParser()
    self.lock = threading.Lock()
    self.running = False
    self.error: str | None = None
    self.times: dict[int, deque] = {}
    self.ohms: dict[int, deque] = {}
    self.latest_raw: dict[int, int] = {}
    self.latest_ohms: dict[int, float | None] = {}
    self.sample_count = 0
    self.start_time = time.time()
    self._thread: threading.Thread | None = None
    self._serial: serial.Serial | None = None

  def _ensure_contact(self, contact: int):
    if contact not in self.times:
      max_len = HISTORY_SECONDS * 60
      self.times[contact] = deque(maxlen=max_len)
      self.ohms[contact] = deque(maxlen=max_len)

  def start(self):
    self.running = True
    self._thread = threading.Thread(target=self._run, daemon=True)
    self._thread.start()

  def stop(self):
    self.running = False
    if self._serial and self._serial.is_open:
      try:
        self._serial.close()
      except serial.SerialException:
        pass

  def _run(self):
    try:
      self._serial = serial.Serial(self.port, BAUD, timeout=0.05)
      self._serial.dtr = True
      self._serial.rts = True
      self._serial.reset_input_buffer()
    except serial.SerialException as exc:
      self.error = f"Could not open {self.port}: {exc}"
      self.running = False
      return
    while self.running:
      try:
        chunk = self._serial.read(self._serial.in_waiting or 1)
      except serial.SerialException as exc:
        self.error = str(exc)
        self.running = False
        break
      if not chunk:
        continue
      now = time.time() - self.start_time
      samples = self.parser.feed(chunk)
      if not samples:
        continue
      with self.lock:
        for contact, raw_value, est_ohms in samples:
          self._ensure_contact(contact)
          self.times[contact].append(now)
          self.ohms[contact].append(est_ohms)
          self.latest_raw[contact] = raw_value
          self.latest_ohms[contact] = est_ohms
          self.sample_count += 1

  def elapsed(self) -> float:
    return time.time() - self.start_time

  def primary_gsr(self) -> float | None:
    with self.lock:
      values = [
        self.latest_ohms[c]
        for c in PRIMARY_GSR_CONTACTS
        if self.latest_ohms.get(c) is not None
      ]
      if not values:
        for c in sorted(self.latest_ohms):
          if self.latest_ohms[c] is not None:
            values.append(self.latest_ohms[c])
      return sum(values) / len(values) if values else None

  def snapshot_since(self, t_start: float) -> list[tuple[float, float]]:
    with self.lock:
      merged: dict[float, list[float]] = {}
      for contact in PRIMARY_GSR_CONTACTS:
        if contact not in self.times:
          continue
        for t, o in zip(self.times[contact], self.ohms[contact]):
          if t >= t_start and o is not None:
            merged.setdefault(t, []).append(o)
      return sorted((t, sum(v) / len(v)) for t, v in merged.items())


class SimulatedCradleReader:
  """Demo reader when no Hand Cradle is connected."""

  def __init__(self):
    self.lock = threading.Lock()
    self.running = False
    self.error: str | None = None
    self.port = "SIMULATED"
    self.times: dict[int, deque] = {1: deque(maxlen=7200), 5: deque(maxlen=7200)}
    self.ohms: dict[int, deque] = {1: deque(maxlen=7200), 5: deque(maxlen=7200)}
    self.latest_raw: dict[int, int] = {1: 32, 5: 32}
    self.latest_ohms: dict[int, float | None] = {1: 47000.0, 5: 47000.0}
    self.sample_count = 0
    self.start_time = time.time()
    self._thread: threading.Thread | None = None
    self._base = 47000.0
    self._stress = 0.0
    self._stress_decay = 0.92

  def set_stress(self, amount: float):
    self._stress = max(self._stress, amount)

  def start(self):
    self.running = True
    self._thread = threading.Thread(target=self._run, daemon=True)
    self._thread.start()

  def stop(self):
    self.running = False

  def _run(self):
    while self.running:
      now = time.time() - self.start_time
      noise = random.gauss(0, 80)
      self._stress *= self._stress_decay
      value = self._base + noise + self._stress
      value = max(5000.0, value)
      with self.lock:
        for contact in (1, 5):
          self.times[contact].append(now)
          self.ohms[contact].append(value + random.gauss(0, 40))
          self.latest_ohms[contact] = value
          self.latest_raw[contact] = max(1, int(47000 * 32 / value))
        self.sample_count += 1
      time.sleep(0.02)

  def elapsed(self) -> float:
    return time.time() - self.start_time

  def primary_gsr(self) -> float | None:
    with self.lock:
      vals = [self.latest_ohms[c] for c in (1, 5) if self.latest_ohms.get(c) is not None]
      return sum(vals) / len(vals) if vals else None

  def snapshot_since(self, t_start: float) -> list[tuple[float, float]]:
    with self.lock:
      merged: dict[float, list[float]] = {}
      for contact in (1, 5):
        for t, o in zip(self.times[contact], self.ohms[contact]):
          if t >= t_start and o is not None:
            merged.setdefault(t, []).append(o)
      return sorted((t, sum(v) / len(v)) for t, v in merged.items())
