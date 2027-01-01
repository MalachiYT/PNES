import numpy as np

CPU_FREQ = 1789773.0

LENGTH_TABLE = [
    10, 254, 20, 2, 40, 4, 80, 6, 160, 8, 60, 10, 14, 12, 26, 14,
    12, 16, 24, 18, 48, 20, 96, 22, 192, 24, 72, 26, 16, 28, 32, 30,
]

DUTY_TABLE = [
    (0, 1, 0, 0, 0, 0, 0, 0),  # 12.5%
    (0, 1, 1, 0, 0, 0, 0, 0),  # 25%
    (0, 1, 1, 1, 1, 0, 0, 0),  # 50%
    (1, 0, 0, 1, 1, 1, 1, 1),  # 25% negated
]

TRIANGLE_SEQ = (
    15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0,
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
)

# Noise periods in CPU cycles for period indices 0..15
NOISE_PERIODS_CPU = (
    4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068,
)


class APU:
    """Minimal but functional NES APU (2 pulses, triangle, noise).

    Clocked once per CPU cycle; internally steps at the APU clock (CPU/2).
    Samples are generated at `sample_rate` and collected in an internal buffer.
    """

    def __init__(self, sample_rate=44100):
        self.sample_rate = sample_rate
        self.ratio = sample_rate / (CPU_FREQ / 2.0)  # samples per APU tick
        self.buffer = []
        self.rem_cpu = 0
        self.sample_acc = 0.0

        # Channel timers / periods (0=pulse1, 1=pulse2, 2=triangle, 3=noise)
        self.timers = [0, 0, 0, 0]
        self.periods = [0, 0, 0, 0]
        self.seq = [0, 0, 0, 0]

        # Length counters / halt flags
        self.lengths = [0, 0, 0, 0]
        self.enabled = [False, False, False, False]

        # Envelope (0=pulse1, 1=pulse2, 3=noise)
        self.duty = [0, 0]
        self.loop = [False, False, False, False]
        self.env_const = [False, False, False]
        self.env_vol = [0, 0, 0]
        self.env_div = [0, 0, 0]
        self.env_decay = [0, 0, 0]
        self.env_start = [False, False, False]

        # Pulse sweep
        self.sweep_enabled = [False, False]
        self.sweep_period = [0, 0]
        self.sweep_negate = [False, False]
        self.sweep_shift = [0, 0]
        self.sweep_div = [0, 0]

        # Triangle linear counter
        self.tri_control = False
        self.tri_reload_val = 0
        self.tri_linear = 0
        self.tri_linear_flag = False

        # Noise
        self.noise_shift = 1
        self.noise_mode = False
        self.periods[3] = NOISE_PERIODS_CPU[0] // 2

        # Frame counter
        self.frame_mode = False  # False = 4-step, True = 5-step
        self.frame_fc = 0

    # ------------------------------------------------------------------ #
    # Register interface
    # ------------------------------------------------------------------ #
    def write_register(self, addr, value):
        value &= 0xFF
        if addr == 0x4000:
            self.duty[0] = value >> 6
            self.loop[0] = bool(value & 0x20)
            self.env_const[0] = bool(value & 0x10)
            self.env_vol[0] = value & 0x0F
        elif addr == 0x4001:
            self.sweep_enabled[0] = bool(value & 0x80)
            self.sweep_period[0] = (value >> 4) & 0x07
            self.sweep_negate[0] = bool(value & 0x08)
            self.sweep_shift[0] = value & 0x07
        elif addr == 0x4002:
            self.periods[0] = (self.periods[0] & 0x700) | value
        elif addr == 0x4003:
            self.periods[0] = (self.periods[0] & 0x0FF) | ((value & 0x07) << 8)
            self.lengths[0] = LENGTH_TABLE[value >> 3]
            self.env_start[0] = True
            self.seq[0] = 0
        elif addr == 0x4004:
            self.duty[1] = value >> 6
            self.loop[1] = bool(value & 0x20)
            self.env_const[1] = bool(value & 0x10)
            self.env_vol[1] = value & 0x0F
        elif addr == 0x4005:
            self.sweep_enabled[1] = bool(value & 0x80)
            self.sweep_period[1] = (value >> 4) & 0x07
            self.sweep_negate[1] = bool(value & 0x08)
            self.sweep_shift[1] = value & 0x07
        elif addr == 0x4006:
            self.periods[1] = (self.periods[1] & 0x700) | value
        elif addr == 0x4007:
            self.periods[1] = (self.periods[1] & 0x0FF) | ((value & 0x07) << 8)
            self.lengths[1] = LENGTH_TABLE[value >> 3]
            self.env_start[1] = True
            self.seq[1] = 0
        elif addr == 0x4008:
            self.tri_control = bool(value & 0x80)
            self.tri_reload_val = value & 0x7F
        elif addr == 0x400A:
            self.periods[2] = (self.periods[2] & 0x700) | value
        elif addr == 0x400B:
            self.periods[2] = (self.periods[2] & 0x0FF) | ((value & 0x07) << 8)
            self.lengths[2] = LENGTH_TABLE[value >> 3]
            self.tri_linear_flag = True
        elif addr == 0x400C:
            self.loop[3] = bool(value & 0x20)
            self.env_const[2] = bool(value & 0x10)
            self.env_vol[2] = value & 0x0F
        elif addr == 0x400E:
            self.noise_mode = bool(value & 0x80)
            period_cpu = NOISE_PERIODS_CPU[value & 0x0F]
            self.periods[3] = max(period_cpu // 2, 1)
        elif addr == 0x400F:
            self.lengths[3] = LENGTH_TABLE[value >> 3]
            self.env_start[2] = True
        elif addr == 0x4015:
            for i in range(4):
                en = bool(value & (1 << i))
                self.enabled[i] = en
                if not en:
                    self.lengths[i] = 0
        elif addr == 0x4017:
            self.frame_mode = bool(value & 0x80)
            self.frame_fc = 0
            if self.frame_mode:
                self._clock_quarter()
                self._clock_half()
        # $4010-$4013 (DMC) and $4014 (DMA) are ignored / handled elsewhere

    def read_status(self):
        value = 0
        for i in range(4):
            if self.lengths[i] > 0:
                value |= 1 << i
        return value

    # ------------------------------------------------------------------ #
    # Frame counter clocks
    # ------------------------------------------------------------------ #
    def _clock_quarter(self):
        # Envelopes
        for i in (0, 1, 2):
            if self.env_start[i]:
                self.env_start[i] = False
                self.env_decay[i] = 15
                self.env_div[i] = self.env_vol[i]
            elif self.env_div[i] == 0:
                self.env_div[i] = self.env_vol[i]
                if self.env_decay[i] == 0:
                    # Loop/halt flag for this envelope (noise uses index 3)
                    env_loop = self.loop[3] if i == 2 else self.loop[i]
                    if env_loop:
                        self.env_decay[i] = 15
                else:
                    self.env_decay[i] -= 1
            else:
                self.env_div[i] -= 1

        # Triangle linear counter
        if self.tri_control or self.tri_linear_flag:
            self.tri_linear = self.tri_reload_val
            self.tri_linear_flag = False
        elif self.tri_linear > 0:
            self.tri_linear -= 1

    def _clock_half(self):
        # Length counters
        for i in range(4):
            if i == 2:
                halt = self.tri_control
            else:
                halt = self.loop[i]
            if not halt and self.lengths[i] > 0:
                self.lengths[i] -= 1

        # Pulse sweeps
        for i in (0, 1):
            if self.sweep_div[i] != 0:
                self.sweep_div[i] -= 1
            else:
                self.sweep_div[i] = self.sweep_period[i]
                if self.sweep_enabled[i] and self.sweep_shift[i] > 0 \
                        and not self._sweep_muted(i):
                    self.periods[i] = self._sweep_target(i)

    def _sweep_target(self, i):
        delta = self.periods[i] >> self.sweep_shift[i]
        if self.sweep_negate[i]:
            return self.periods[i] - delta - 1
        return self.periods[i] + delta

    def _sweep_muted(self, i):
        if self.periods[i] < 8:
            return True
        if not self.sweep_negate[i] and self._sweep_target(i) > 0x7FF:
            return True
        return False

    # ------------------------------------------------------------------ #
    # Per-channel output helpers
    # ------------------------------------------------------------------ #
    def _env_output(self, i):
        return self.env_vol[i] if self.env_const[i] else self.env_decay[i]

    def _pulse_output(self, i):
        if self.lengths[i] == 0 or self.periods[i] < 8:
            return 0
        if self.sweep_enabled[i] and self.sweep_shift[i] > 0 and self._sweep_muted(i):
            return 0
        if not DUTY_TABLE[self.duty[i]][self.seq[i]]:
            return 0
        return self._env_output(i)

    def _triangle_output(self):
        if self.lengths[2] == 0 or self.tri_linear == 0:
            return 0
        return TRIANGLE_SEQ[self.seq[2]]

    def _noise_output(self):
        if self.lengths[3] == 0 or (self.noise_shift & 1):
            return 0
        return self._env_output(2)

    def _mix(self):
        p1 = self._pulse_output(0)
        p2 = self._pulse_output(1)
        pulse_sum = p1 + p2
        if pulse_sum:
            pulse_out = 95.88 / (8128.0 / pulse_sum + 100.0)
        else:
            pulse_out = 0.0

        tri = self._triangle_output()
        noise = self._noise_output()
        tnd = tri / 8227.0 + noise / 12241.0
        if tnd:
            tnd_out = 159.79 / (1.0 / tnd + 100.0)
        else:
            tnd_out = 0.0

        return int((pulse_out + tnd_out) * 30000.0)

    # ------------------------------------------------------------------ #
    # Clocking
    # ------------------------------------------------------------------ #
    def step(self, cpu_cycles):
        """Advance the APU by `cpu_cycles` CPU cycles."""
        total = self.rem_cpu + cpu_cycles
        ticks = total >> 1
        self.rem_cpu = total & 1
        if ticks <= 0:
            return

        timers = self.timers
        periods = self.periods
        seq = self.seq
        lengths = self.lengths
        buffer = self.buffer

        frame_fc = self.frame_fc
        sample_acc = self.sample_acc
        ratio = self.ratio
        noise_shift = self.noise_shift
        noise_mode = self.noise_mode

        for _ in range(ticks):
            # Pulse 1
            t = timers[0] - 1
            if t <= 0:
                t = periods[0] + 1
                seq[0] = (seq[0] + 1) & 7
            timers[0] = t

            # Pulse 2
            t = timers[1] - 1
            if t <= 0:
                t = periods[1] + 1
                seq[1] = (seq[1] + 1) & 7
            timers[1] = t

            # Triangle (timer runs at CPU rate; we step 2 CPU cycles per tick)
            t = timers[2] - 2
            if t <= 0:
                t = periods[2] + 1
                seq[2] = (seq[2] + 1) & 31
            timers[2] = t

            # Noise
            t = timers[3] - 1
            if t <= 0:
                t = periods[3]
                tap = 6 if noise_mode else 1
                bit = (noise_shift ^ (noise_shift >> tap)) & 1
                noise_shift = (noise_shift >> 1) | (bit << 14)
            timers[3] = t

            # Frame counter (thresholds are in APU ticks = CPU cycles / 2)
            frame_fc += 1
            if not self.frame_mode:  # 4-step sequence
                if frame_fc == 3728:
                    self._clock_quarter()
                elif frame_fc == 7456:
                    self._clock_quarter()
                    self._clock_half()
                elif frame_fc == 11185:
                    self._clock_quarter()
                elif frame_fc == 14914:
                    self._clock_half()
                elif frame_fc >= 14915:
                    frame_fc = 0
            else:  # 5-step sequence
                if frame_fc == 3728 or frame_fc == 11185:
                    self._clock_quarter()
                elif frame_fc == 7456:
                    self._clock_quarter()
                    self._clock_half()
                elif frame_fc == 14914:
                    self._clock_half()
                elif frame_fc >= 18641:
                    frame_fc = 0

            # Resample
            sample_acc += ratio
            if sample_acc >= 1.0:
                sample_acc -= 1.0
                buffer.append(self._mix())

        self.frame_fc = frame_fc
        self.sample_acc = sample_acc
        self.noise_shift = noise_shift

    def take_samples(self):
        """Return and clear the buffered samples as an (N, 2) int16 array."""
        if not self.buffer:
            return np.zeros((0, 2), dtype=np.int16)
        mono = np.fromiter(self.buffer, dtype=np.int16)
        self.buffer = []
        return np.column_stack((mono, mono))
