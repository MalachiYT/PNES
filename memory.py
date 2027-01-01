class Memory:
    def __init__(self, cpu, ppu, apu=None):
        self.cpu = cpu
        self.ppu = ppu
        self.apu = apu
        self.cartridge = ppu.cartridge
        self.ram = [0] * 0x800  # 2KB RAM (mirrored)
        self.controller_state = [0] * 8
        self.controller_latch = [0] * 8
        self.strobe = False

    def update_controller(self, buttons):
        self.controller_state = buttons

    def read(self, address):
        address &= 0xFFFF
        if address < 0x2000:
            return self.ram[address % 0x800]  # RAM mirroring
        elif 0x2000 <= address < 0x4000:
            return self.ppu.read_register(address & 0x2007)
        elif address == 0x4015:
            return self.apu.read_status() if self.apu else 0
        elif 0x4000 <= address <= 0x4013:
            return 0  # APU registers are write-only
        elif address == 0x4016:
            if self.strobe:
                return self.controller_state[0]
            
            val = self.controller_latch[0]
            # Shift register behavior (fill with 1s after reading 8 bits)
            self.controller_latch = self.controller_latch[1:] + [1]
            return val
        elif address >= 0x4020:
            return self.cartridge.cpu_read(address)
        else:
            return 0

    def write(self, address, value):
        address &= 0xFFFF
        if address < 0x2000:
            self.ram[address % 0x800] = value
        elif 0x2000 <= address < 0x4000:
            self.ppu.write_register(address & 0x2007, value)
        elif address == 0x4014: # OAM DMA
            self.cpu.do_oam_dma(value)
        elif (0x4000 <= address <= 0x4013) or address == 0x4015 or address == 0x4017:
            if self.apu:
                self.apu.write_register(address, value)
        elif address == 0x4016:
            self.strobe = (value & 1) == 1
            if self.strobe:
                self.controller_latch = self.controller_state[:]
        elif address >= 0x4020:
            self.cartridge.cpu_write(address, value)