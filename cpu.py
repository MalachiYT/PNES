# Base cycle counts for all 256 opcodes (page-cross penalties and branch
# taken penalties are added where relevant in execute()).
_CYCLE_ROWS = [
    [7, 6, 2, 8, 3, 3, 5, 5, 3, 2, 2, 2, 4, 4, 6, 6],
    [2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7],
    [6, 6, 2, 8, 3, 3, 5, 5, 4, 2, 2, 2, 4, 4, 6, 6],
    [2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7],
    [6, 6, 2, 8, 3, 3, 5, 5, 3, 2, 2, 2, 3, 4, 6, 6],
    [2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7],
    [6, 6, 2, 8, 3, 3, 5, 5, 4, 2, 2, 2, 5, 4, 6, 6],
    [2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7],
    [2, 6, 2, 6, 3, 3, 3, 3, 2, 2, 2, 2, 4, 4, 4, 4],
    [2, 6, 2, 6, 4, 4, 4, 4, 2, 5, 2, 5, 5, 5, 5, 5],
    [2, 6, 2, 6, 3, 3, 3, 3, 2, 2, 2, 2, 4, 4, 4, 4],
    [2, 5, 2, 5, 4, 4, 4, 4, 2, 4, 2, 4, 4, 4, 4, 4],
    [2, 6, 2, 8, 3, 3, 5, 5, 2, 2, 2, 2, 4, 4, 6, 6],
    [2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7],
    [2, 6, 2, 8, 3, 3, 5, 5, 2, 2, 2, 2, 4, 4, 6, 6],
    [2, 5, 2, 8, 4, 4, 6, 6, 2, 4, 2, 7, 4, 4, 7, 7],
]
CYCLE_TABLE = [c for row in _CYCLE_ROWS for c in row]


class CPU:
    def __init__(self):
        self.A = 0
        self.X = 0
        self.Y = 0
        self.PC = 0
        self.SP = 0xFD  # Stack starts at 0xFD
        self.SR = 0
        self.memory = [0] * 0x10000  # 64KB
        self.ppu = None  # PPU reference
        self.bus = None
        self._cycles = 0

    def connect_ppu(self, ppu):
        self.ppu = ppu

    def connect_bus(self, bus):
        self.bus = bus

    def read_byte(self, address):
        if self.bus:
            return self.bus.read(address)
        address &= 0xFFFF
        return self.memory[address]

    def write_byte(self, address, value):
        if self.bus:
            self.bus.write(address, value)
            return
        address &= 0xFFFF
        self.memory[address] = value & 0xFF

    def read_word(self, address):
        return self.read_byte(address) | (self.read_byte(address + 1) << 8)

    def reset(self):
        self.PC = self.read_word(0xFFFC)

    def push_stack(self, value):
        self.write_byte(0x100 + self.SP, value)
        self.SP = (self.SP - 1) & 0xFF

    def pop_stack(self):
        self.SP = (self.SP + 1) & 0xFF
        return self.read_byte(0x100 + self.SP)

    def nmi(self):
        self.push_stack((self.PC >> 8) & 0xFF)
        self.push_stack(self.PC & 0xFF)
        # Push SR with Bit 5 set (unused) and Bit 4 clear (Break)
        self.push_stack((self.SR | 0x20) & ~0x10)
        self.SR |= 0x04  # Set interrupt disable (I)
        self.PC = self.read_word(0xFFFA)

    def do_oam_dma(self, page):
        """Perform OAM DMA transfer."""
        base_addr = page << 8
        for i in range(256):
            self.ppu.oam_data[(self.ppu.oam_addr + i) & 0xFF] = self.read_byte(base_addr + i)

    def compare(self, reg, value):
        result = (reg - value) & 0xFF
        if reg >= value:
            self.SR |= 0x01 # Set Carry
        else:
            self.SR &= ~0x01 # Clear Carry
        self.update_flags(result)

    def execute(self):
        opcode = self.read_byte(self.PC)  # FIXED INDENTATION HERE
        # print(f"CPU: PC={hex(self.PC)} Op={hex(opcode)} A={hex(self.A)} X={hex(self.X)} Y={hex(self.Y)} SP={hex(self.SP)}")
        self.PC += 1
        self._cycles = CYCLE_TABLE[opcode]

        # LDA Immediate (0xA9)
        if opcode == 0xA9:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.A = value
            self.update_flags(self.A)

        # LDA Zero Page (0xA5)
        elif opcode == 0xA5:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.A = self.read_byte(addr)
            self.update_flags(self.A)

        # LDA Zero Page, X (0xB5)
        elif opcode == 0xB5:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.A = self.read_byte(addr)
            self.update_flags(self.A)

        # LDA Absolute (0xAD)
        elif opcode == 0xAD:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.A = self.read_byte(addr)
            self.update_flags(self.A)

        # LDA Absolute, X (0xBD)
        elif opcode == 0xBD:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.A = self.read_byte(addr)
            self.update_flags(self.A)

        # LDA Absolute, Y (0xB9)
        elif opcode == 0xB9:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.A = self.read_byte(addr)
            self.update_flags(self.A)

        # LDA Indirect, X (0xA1)
        elif opcode == 0xA1:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.A = self.read_byte(addr)
            self.update_flags(self.A)

        # LDA Indirect, Y (0xB1)
        elif opcode == 0xB1:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.A = self.read_byte(addr)
            self.update_flags(self.A)
    
        # LDX Immediate (0xA2)
        elif opcode == 0xA2:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.X = value
            self.update_flags(self.X)
    
        # LDX Zero Page (0xA6)
        elif opcode == 0xA6:
            addr = self.read_byte(self.PC)
            self.PC += 1
            value = self.read_byte(addr)
            self.X = value
            self.update_flags(self.X)

        # LDX Zero Page, Y (0xB6)
        elif opcode == 0xB6:
            addr = (self.read_byte(self.PC) + self.Y) & 0xFF
            self.PC += 1
            self.X = self.read_byte(addr)
            self.update_flags(self.X)

        # LDX Absolute (0xAE)
        elif opcode == 0xAE:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.X = self.read_byte(addr)
            self.update_flags(self.X)

        # LDX Absolute, Y (0xBE)
        elif opcode == 0xBE:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.X = self.read_byte(addr)
            self.update_flags(self.X)

        # LDY Immediate (0xA0)
        elif opcode == 0xA0:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.Y = value
            self.update_flags(self.Y)

        # LDY Zero Page (0xA4)
        elif opcode == 0xA4:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.Y = self.read_byte(addr)
            self.update_flags(self.Y)

        # LDY Zero Page, X (0xB4)
        elif opcode == 0xB4:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.Y = self.read_byte(addr)
            self.update_flags(self.Y)

        # LDY Absolute (0xAC)
        elif opcode == 0xAC:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.Y = self.read_byte(addr)
            self.update_flags(self.Y)

        # LDY Absolute, X (0xBC)
        elif opcode == 0xBC:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.Y = self.read_byte(addr)
            self.update_flags(self.Y)
    
        # STA Absolute (0x8D)
        elif opcode == 0x8D:
            addr = self.read_word(self.PC)
            self.write_byte(addr, self.A)
            self.PC += 2

        # STA Zero Page (0x85)
        elif opcode == 0x85:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.write_byte(addr, self.A)

        # STA Zero Page, X (0x95)
        elif opcode == 0x95:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.write_byte(addr, self.A)

        # STA Absolute, X (0x9D)
        elif opcode == 0x9D:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.write_byte(addr, self.A)

        # STA Absolute, Y (0x99)
        elif opcode == 0x99:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.write_byte(addr, self.A)

        # STA Indirect, X (0x81)
        elif opcode == 0x81:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.write_byte(addr, self.A)

        # STA Indirect, Y (0x91)
        elif opcode == 0x91:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.write_byte(addr, self.A)
    
        # STX Absolute (0x8E)
        elif opcode == 0x8E:
            addr = self.read_word(self.PC)
            self.write_byte(addr, self.X)
            self.PC += 2

        # STX Zero Page (0x86)
        elif opcode == 0x86:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.write_byte(addr, self.X)

        # STX Zero Page, Y (0x96)
        elif opcode == 0x96:
            addr = (self.read_byte(self.PC) + self.Y) & 0xFF
            self.PC += 1
            self.write_byte(addr, self.X)

        # STY Zero Page (0x84)
        elif opcode == 0x84:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.write_byte(addr, self.Y)

        # STY Zero Page, X (0x94)
        elif opcode == 0x94:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.write_byte(addr, self.Y)

        # STY Absolute (0x8C)
        elif opcode == 0x8C:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.write_byte(addr, self.Y)

        # ADC Immediate (0x69)
        elif opcode == 0x69:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.adc(value)

        # ADC Zero Page (0x65)
        elif opcode == 0x65:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.adc(self.read_byte(addr))
        
        # ADC Zero Page, X (0x75)
        elif opcode == 0x75:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.adc(self.read_byte(addr))

        # ADC Absolute (0x6D)
        elif opcode == 0x6D:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.adc(self.read_byte(addr))

        # ADC Absolute, X (0x7D)
        elif opcode == 0x7D:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.adc(self.read_byte(addr))

        # ADC Absolute, Y (0x79)
        elif opcode == 0x79:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.adc(self.read_byte(addr))

        # ADC Indirect, X (0x61)
        elif opcode == 0x61:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.adc(self.read_byte(addr))

        # ADC Indirect, Y (0x71)
        elif opcode == 0x71:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.adc(self.read_byte(addr))

        # SBC Immediate (0xE9)
        elif opcode == 0xE9:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.sbc(value)

        # SBC Zero Page (0xE5)
        elif opcode == 0xE5:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.sbc(self.read_byte(addr))

        # SBC Zero Page, X (0xF5)
        elif opcode == 0xF5:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.sbc(self.read_byte(addr))

        # SBC Absolute (0xED)
        elif opcode == 0xED:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.sbc(self.read_byte(addr))

        # SBC Absolute, X (0xFD)
        elif opcode == 0xFD:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.sbc(self.read_byte(addr))

        # SBC Absolute, Y (0xF9)
        elif opcode == 0xF9:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.sbc(self.read_byte(addr))

        # SBC Indirect, X (0xE1)
        elif opcode == 0xE1:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.sbc(self.read_byte(addr))

        # SBC Indirect, Y (0xF1)
        elif opcode == 0xF1:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.sbc(self.read_byte(addr))

        # INC Zero Page (0xE6)
        elif opcode == 0xE6:
            addr = self.read_byte(self.PC)
            self.PC += 1
            value = (self.read_byte(addr) + 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # INC Zero Page, X (0xF6)
        elif opcode == 0xF6:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            value = (self.read_byte(addr) + 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # INC Absolute (0xEE)
        elif opcode == 0xEE:
            addr = self.read_word(self.PC)
            self.PC += 2
            value = (self.read_byte(addr) + 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # INC Absolute, X (0xFE)
        elif opcode == 0xFE:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            value = (self.read_byte(addr) + 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # DEC Zero Page (0xC6)
        elif opcode == 0xC6:
            addr = self.read_byte(self.PC)
            self.PC += 1
            value = (self.read_byte(addr) - 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # DEC Zero Page, X (0xD6)
        elif opcode == 0xD6:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            value = (self.read_byte(addr) - 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # DEC Absolute (0xCE)
        elif opcode == 0xCE:
            addr = self.read_word(self.PC)
            self.PC += 2
            value = (self.read_byte(addr) - 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # DEC Absolute, X (0xDE)
        elif opcode == 0xDE:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            value = (self.read_byte(addr) - 1) & 0xFF
            self.write_byte(addr, value)
            self.update_flags(value)

        # INX (0xE8)
        elif opcode == 0xE8:
            self.X = (self.X + 1) & 0xFF
            self.update_flags(self.X)

        # INY (0xC8)
        elif opcode == 0xC8:
            self.Y = (self.Y + 1) & 0xFF
            self.update_flags(self.Y)

        # DEX (0xCA)
        elif opcode == 0xCA:
            self.X = (self.X - 1) & 0xFF
            self.update_flags(self.X)

        # DEY (0x88)
        elif opcode == 0x88:
            self.Y = (self.Y - 1) & 0xFF
            self.update_flags(self.Y)

        # JSR (0x20)
        elif opcode == 0x20:
            target_addr = self.read_word(self.PC)
            # Push address of the last byte of this instruction onto the stack
            # RTS will pop and add 1 to get to the next instruction
            return_addr = self.PC + 1
            self.push_stack((return_addr >> 8) & 0xFF)
            self.push_stack(return_addr & 0xFF)
            self.PC = target_addr

        # RTS (0x60)
        elif opcode == 0x60:
            low = self.pop_stack()
            high = self.pop_stack()
            self.PC = ((high << 8) | low) + 1

        # PHA (0x48)
        elif opcode == 0x48:
            self.push_stack(self.A)

        # PLA (0x68)
        elif opcode == 0x68:
            self.A = self.pop_stack()
            self.update_flags(self.A)

        # PHP (0x08)
        elif opcode == 0x08:
            # Push SR with B flag and bit 5 set
            self.push_stack(self.SR | 0x30)

        # PLP (0x28)
        elif opcode == 0x28:
            self.SR = (self.pop_stack() & 0xCF) | (self.SR & 0x30)
        # AND Immediate (0x29)
        elif opcode == 0x29:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.A &= value
            self.update_flags(self.A)

        # AND Zero Page (0x25)
        elif opcode == 0x25:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.A &= self.read_byte(addr)
            self.update_flags(self.A)

        # AND Zero Page, X (0x35)
        elif opcode == 0x35:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.A &= self.read_byte(addr)
            self.update_flags(self.A)

        # AND Absolute (0x2D)
        elif opcode == 0x2D:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.A &= self.read_byte(addr)
            self.update_flags(self.A)

        # AND Absolute, X (0x3D)
        elif opcode == 0x3D:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.A &= self.read_byte(addr)
            self.update_flags(self.A)

        # AND Absolute, Y (0x39)
        elif opcode == 0x39:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.A &= self.read_byte(addr)
            self.update_flags(self.A)

        # AND Indirect, X (0x21)
        elif opcode == 0x21:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.A &= self.read_byte(addr)
            self.update_flags(self.A)

        # AND Indirect, Y (0x31)
        elif opcode == 0x31:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.A &= self.read_byte(addr)
            self.update_flags(self.A)

        # TXS (0x9A)
        elif opcode == 0x9A:
            self.SP = self.X
    
        # JMP Absolute (0x4C)
        elif opcode == 0x4C:
            self.PC = self.read_word(self.PC)

        # RTI (0x40)
        elif opcode == 0x40:
            self.SR = (self.pop_stack() & 0xCF) | (self.SR & 0x30)
            low = self.pop_stack()
            high = self.pop_stack()
            self.PC = (high << 8) | low

        # JMP Indirect (0x6C)
        elif opcode == 0x6C:
            addr = self.read_word(self.PC)
            # Emulate 6502 hardware bug: if low byte is 0xFF, high byte is fetched from start of page
            if (addr & 0xFF) == 0xFF:
                low = self.read_byte(addr)
                high = self.read_byte(addr & 0xFF00)
                self.PC = (high << 8) | low
            else:
                self.PC = self.read_word(addr)

        # CMP Immediate (0xC9)
        elif opcode == 0xC9:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.compare(self.A, value)

        # CMP Zero Page (0xC5)
        elif opcode == 0xC5:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.compare(self.A, self.read_byte(addr))

        # CMP Zero Page, X (0xD5)
        elif opcode == 0xD5:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.compare(self.A, self.read_byte(addr))

        # CMP Absolute (0xCD)
        elif opcode == 0xCD:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.compare(self.A, self.read_byte(addr))

        # CMP Absolute, X (0xDD)
        elif opcode == 0xDD:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.compare(self.A, self.read_byte(addr))

        # CMP Absolute, Y (0xD9)
        elif opcode == 0xD9:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.compare(self.A, self.read_byte(addr))

        # CMP Indirect, X (0xC1)
        elif opcode == 0xC1:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.compare(self.A, self.read_byte(addr))

        # CMP Indirect, Y (0xD1)
        elif opcode == 0xD1:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.compare(self.A, self.read_byte(addr))

        # CPX Immediate (0xE0)
        elif opcode == 0xE0:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.compare(self.X, value)

        # CPX Zero Page (0xE4)
        elif opcode == 0xE4:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.compare(self.X, self.read_byte(addr))

        # CPX Absolute (0xEC)
        elif opcode == 0xEC:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.compare(self.X, self.read_byte(addr))

        # CPY Immediate (0xC0)
        elif opcode == 0xC0:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.compare(self.Y, value)

        # CPY Zero Page (0xC4)
        elif opcode == 0xC4:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.compare(self.Y, self.read_byte(addr))

        # CPY Absolute (0xCC)
        elif opcode == 0xCC:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.compare(self.Y, self.read_byte(addr))

        # BNE (0xD0) - Branch if Not Equal (Z=0)
        elif opcode == 0xD0:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if not (self.SR & 0x02):
                if offset & 0x80: offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # BEQ (0xF0) - Branch if Equal (Z=1)
        elif opcode == 0xF0:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if (self.SR & 0x02):
                if offset & 0x80: offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # BMI (0x30) - Branch if Minus (N=1)
        elif opcode == 0x30:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if (self.SR & 0x80):
                if offset & 0x80: offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # BCC (0x90) - Branch if Carry Clear (C=0)
        elif opcode == 0x90:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if not (self.SR & 0x01):
                if offset & 0x80: offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # BCS (0xB0) - Branch if Carry Set (C=1)
        elif opcode == 0xB0:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if (self.SR & 0x01):
                if offset & 0x80: offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # BVC (0x50) - Branch if Overflow Clear (V=0)
        elif opcode == 0x50:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if not (self.SR & 0x40):
                if offset & 0x80: offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # BVS (0x70) - Branch if Overflow Set (V=1)
        elif opcode == 0x70:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if (self.SR & 0x40):
                if offset & 0x80: offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # ORA Immediate (0x09)
        elif opcode == 0x09:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.A |= value
            self.update_flags(self.A)

        # ORA Zero Page (0x05)
        elif opcode == 0x05:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.A |= self.read_byte(addr)
            self.update_flags(self.A)

        # ORA Zero Page, X (0x15)
        elif opcode == 0x15:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.A |= self.read_byte(addr)
            self.update_flags(self.A)

        # ORA Absolute (0x0D)
        elif opcode == 0x0D:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.A |= self.read_byte(addr)
            self.update_flags(self.A)

        # ORA Absolute, X (0x1D)
        elif opcode == 0x1D:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.A |= self.read_byte(addr)
            self.update_flags(self.A)

        # ORA Absolute, Y (0x19)
        elif opcode == 0x19:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.A |= self.read_byte(addr)
            self.update_flags(self.A)

        # ORA Indirect, X (0x01)
        elif opcode == 0x01:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.A |= self.read_byte(addr)
            self.update_flags(self.A)

        # ORA Indirect, Y (0x11)
        elif opcode == 0x11:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.A |= self.read_byte(addr)
            self.update_flags(self.A)

        # EOR Immediate (0x49)
        elif opcode == 0x49:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.A ^= value
            self.update_flags(self.A)

        # EOR Zero Page (0x45)
        elif opcode == 0x45:
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.A ^= self.read_byte(addr)
            self.update_flags(self.A)

        # EOR Zero Page, X (0x55)
        elif opcode == 0x55:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.A ^= self.read_byte(addr)
            self.update_flags(self.A)

        # EOR Absolute (0x4D)
        elif opcode == 0x4D:
            addr = self.read_word(self.PC)
            self.PC += 2
            self.A ^= self.read_byte(addr)
            self.update_flags(self.A)

        # EOR Absolute, X (0x5D)
        elif opcode == 0x5D:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.A ^= self.read_byte(addr)
            self.update_flags(self.A)

        # EOR Absolute, Y (0x59)
        elif opcode == 0x59:
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.A ^= self.read_byte(addr)
            self.update_flags(self.A)

        # EOR Indirect, X (0x41)
        elif opcode == 0x41:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.A ^= self.read_byte(addr)
            self.update_flags(self.A)

        # EOR Indirect, Y (0x51)
        elif opcode == 0x51:
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.A ^= self.read_byte(addr)
            self.update_flags(self.A)

        # TAX (0xAA)
        elif opcode == 0xAA:
            self.X = self.A
            self.update_flags(self.X)

        # TAY (0xA8)
        elif opcode == 0xA8:
            self.Y = self.A
            self.update_flags(self.Y)

        # TSX (0xBA)
        elif opcode == 0xBA:
            self.X = self.SP
            self.update_flags(self.X)

        # TXA (0x8A)
        elif opcode == 0x8A:
            self.A = self.X
            self.update_flags(self.A)

        # TYA (0x98)
        elif opcode == 0x98:
            self.A = self.Y
            self.update_flags(self.A)

        # ASL Accumulator (0x0A)
        elif opcode == 0x0A:
            if self.A & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            self.A = (self.A << 1) & 0xFF
            self.update_flags(self.A)

        # ASL Zero Page (0x06)
        elif opcode == 0x06:
            addr = self.read_byte(self.PC)
            self.PC += 1
            val = self.read_byte(addr)
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val << 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ASL Zero Page, X (0x16)
        elif opcode == 0x16:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            val = self.read_byte(addr)
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val << 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ASL Absolute (0x0E)
        elif opcode == 0x0E:
            addr = self.read_word(self.PC)
            self.PC += 2
            val = self.read_byte(addr)
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val << 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ASL Absolute, X (0x1E)
        elif opcode == 0x1E:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            val = self.read_byte(addr)
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val << 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # LSR Accumulator (0x4A)
        elif opcode == 0x4A:
            if self.A & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            self.A = (self.A >> 1) & 0xFF
            self.update_flags(self.A)

        # LSR Zero Page (0x46)
        elif opcode == 0x46:
            addr = self.read_byte(self.PC)
            self.PC += 1
            val = self.read_byte(addr)
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val >> 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # LSR Zero Page, X (0x56)
        elif opcode == 0x56:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            val = self.read_byte(addr)
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val >> 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # LSR Absolute (0x4E)
        elif opcode == 0x4E:
            addr = self.read_word(self.PC)
            self.PC += 2
            val = self.read_byte(addr)
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val >> 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # LSR Absolute, X (0x5E)
        elif opcode == 0x5E:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            val = self.read_byte(addr)
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = (val >> 1) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROL Accumulator (0x2A)
        elif opcode == 0x2A:
            carry = 1 if (self.SR & 0x01) else 0
            if self.A & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            self.A = ((self.A << 1) | carry) & 0xFF
            self.update_flags(self.A)

        # ROL Zero Page (0x26)
        elif opcode == 0x26:
            addr = self.read_byte(self.PC)
            self.PC += 1
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val << 1) | carry) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROL Zero Page, X (0x36)
        elif opcode == 0x36:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val << 1) | carry) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROL Absolute (0x2E)
        elif opcode == 0x2E:
            addr = self.read_word(self.PC)
            self.PC += 2
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val << 1) | carry) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROL Absolute, X (0x3E)
        elif opcode == 0x3E:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val << 1) | carry) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROR Accumulator (0x6A)
        elif opcode == 0x6A:
            carry = 1 if (self.SR & 0x01) else 0
            if self.A & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            self.A = ((self.A >> 1) | (carry << 7)) & 0xFF
            self.update_flags(self.A)

        # ROR Zero Page (0x66)
        elif opcode == 0x66:
            addr = self.read_byte(self.PC)
            self.PC += 1
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val >> 1) | (carry << 7)) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROR Zero Page, X (0x76)
        elif opcode == 0x76:
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val >> 1) | (carry << 7)) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROR Absolute (0x6E)
        elif opcode == 0x6E:
            addr = self.read_word(self.PC)
            self.PC += 2
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val >> 1) | (carry << 7)) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # ROR Absolute, X (0x7E)
        elif opcode == 0x7E:
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            val = self.read_byte(addr)
            carry = 1 if (self.SR & 0x01) else 0
            if val & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            val = ((val >> 1) | (carry << 7)) & 0xFF
            self.write_byte(addr, val)
            self.update_flags(val)

        # BIT Zero Page (0x24)
        elif opcode == 0x24:
            addr = self.read_byte(self.PC)
            self.PC += 1
            value = self.read_byte(addr)
            # Z flag
            if self.A & value == 0:
                self.SR |= 0x02
            else:
                self.SR &= ~0x02
            # N flag
            self.SR = (self.SR & 0x7F) | (value & 0x80)
            # V flag
            self.SR = (self.SR & 0xBF) | (value & 0x40)
    
        # BIT Absolute (0x2C)
        elif opcode == 0x2C:
            addr = self.read_word(self.PC)
            self.PC += 2
            value = self.read_byte(addr)
            # Z flag
            if self.A & value == 0:
                self.SR |= 0x02
            else:
                self.SR &= ~0x02
            # N flag
            self.SR = (self.SR & 0x7F) | (value & 0x80)
            # V flag
            self.SR = (self.SR & 0xBF) | (value & 0x40)

        # BPL (0x10)
        elif opcode == 0x10:
            offset = self.read_byte(self.PC)
            self.PC += 1
            if not (self.SR & 0x80):
                if offset & 0x80:
                    offset -= 0x100
                self.PC += offset
                self._cycles += 1

        # BRK (0x00)
        elif opcode == 0x00:
            self.PC += 1
            self.push_stack((self.PC >> 8) & 0xFF)
            self.push_stack(self.PC & 0xFF)
            self.SR |= 0x10 # Set B flag
            self.push_stack(self.SR)
            self.SR |= 0x04 # Set interrupt disable flag
            self.PC = self.read_word(0xFFFE)
    
        # CLC (0x18)
        elif opcode == 0x18:
            self.SR &= ~0x01

        # SEC (0x38)
        elif opcode == 0x38:
            self.SR |= 0x01

        # CLI (0x58)
        elif opcode == 0x58:
            self.SR &= ~0x04

        # SEI (0x78)
        elif opcode == 0x78:
            self.SR |= 0x04 # Set interrupt disable flag
    
        # CLV (0xB8)
        elif opcode == 0xB8:
            self.SR &= ~0x40

        # CLD (0xD8)
        elif opcode == 0xD8:
            self.SR &= ~0x08  # Clear decimal mode flag

        # SED (0xF8)
        elif opcode == 0xF8:
            self.SR |= 0x08
    
        # NOP (0xEA)
        elif opcode == 0xEA:
            pass  # Do nothing

        # --- Unofficial Opcodes ---

        # SLO (ASL + ORA)
        elif opcode == 0x07: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.slo(addr)
        elif opcode == 0x17: # Zero Page, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.slo(addr)
        elif opcode == 0x0F: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.slo(addr)
        elif opcode == 0x1F: # Absolute, X
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.slo(addr)
        elif opcode == 0x1B: # Absolute, Y
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.slo(addr)
        elif opcode == 0x03: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.slo(addr)
        elif opcode == 0x13: # Indirect, Y
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.slo(addr)

        # RRA (ROR + ADC)
        elif opcode == 0x67: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.rra(addr)
        elif opcode == 0x77: # Zero Page, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.rra(addr)
        elif opcode == 0x6F: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.rra(addr)
        elif opcode == 0x7F: # Absolute, X
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.rra(addr)
        elif opcode == 0x7B: # Absolute, Y
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.rra(addr)
        elif opcode == 0x63: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.rra(addr)
        elif opcode == 0x73: # Indirect, Y
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.rra(addr)

        # RLA (ROL + AND)
        elif opcode == 0x27: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.rla(addr)
        elif opcode == 0x37: # Zero Page, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.rla(addr)
        elif opcode == 0x2F: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.rla(addr)
        elif opcode == 0x3F: # Absolute, X
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.rla(addr)
        elif opcode == 0x3B: # Absolute, Y
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.rla(addr)
        elif opcode == 0x23: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.rla(addr)
        elif opcode == 0x33: # Indirect, Y
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.rla(addr)

        # SRE (LSR + EOR)
        elif opcode == 0x47: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.sre(addr)
        elif opcode == 0x57: # Zero Page, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.sre(addr)
        elif opcode == 0x4F: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.sre(addr)
        elif opcode == 0x5F: # Absolute, X
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.sre(addr)
        elif opcode == 0x5B: # Absolute, Y
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.sre(addr)
        elif opcode == 0x43: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.sre(addr)
        elif opcode == 0x53: # Indirect, Y
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.sre(addr)

        # LAX (LDA + LDX)
        elif opcode == 0xA7: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.lax(addr)
        elif opcode == 0xB7: # Zero Page, Y
            addr = (self.read_byte(self.PC) + self.Y) & 0xFF
            self.PC += 1
            self.lax(addr)
        elif opcode == 0xAF: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.lax(addr)
        elif opcode == 0xBF: # Absolute, Y
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.lax(addr)
        elif opcode == 0xA3: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.lax(addr)
        elif opcode == 0xB3: # Indirect, Y
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.lax(addr)

        # SAX (STA & STX)
        elif opcode == 0x87: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.sax(addr)
        elif opcode == 0x97: # Zero Page, Y
            addr = (self.read_byte(self.PC) + self.Y) & 0xFF
            self.PC += 1
            self.sax(addr)
        elif opcode == 0x8F: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.sax(addr)
        elif opcode == 0x83: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.sax(addr)

        # DCP (DEC + CMP)
        elif opcode == 0xC7: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.dcp(addr)
        elif opcode == 0xD7: # Zero Page, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.dcp(addr)
        elif opcode == 0xCF: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.dcp(addr)
        elif opcode == 0xDF: # Absolute, X
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.dcp(addr)
        elif opcode == 0xDB: # Absolute, Y
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.dcp(addr)
        elif opcode == 0xC3: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.dcp(addr)
        elif opcode == 0xD3: # Indirect, Y
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.dcp(addr)

        # ISC (INC + SBC)
        elif opcode == 0xE7: # Zero Page
            addr = self.read_byte(self.PC)
            self.PC += 1
            self.isc(addr)
        elif opcode == 0xF7: # Zero Page, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            self.isc(addr)
        elif opcode == 0xEF: # Absolute
            addr = self.read_word(self.PC)
            self.PC += 2
            self.isc(addr)
        elif opcode == 0xFF: # Absolute, X
            addr = self.read_word(self.PC) + self.X
            self.PC += 2
            self.isc(addr)
        elif opcode == 0xFB: # Absolute, Y
            addr = self.read_word(self.PC) + self.Y
            self.PC += 2
            self.isc(addr)
        elif opcode == 0xE3: # Indirect, X
            addr = (self.read_byte(self.PC) + self.X) & 0xFF
            self.PC += 1
            addr = self.read_word(addr)
            self.isc(addr)
        elif opcode == 0xF3: # Indirect, Y
            addr = self.read_byte(self.PC)
            self.PC += 1
            addr = self.read_word(addr) + self.Y
            self.isc(addr)

        # ANC (AND + Carry)
        elif opcode in [0x0B, 0x2B]:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.A &= value
            self.update_flags(self.A)
            if self.SR & 0x80: self.SR |= 0x01
            else: self.SR &= ~0x01

        # ALR (AND + LSR)
        elif opcode == 0x4B:
            value = self.read_byte(self.PC)
            self.PC += 1
            self.A &= value
            if self.A & 0x01: self.SR |= 0x01
            else: self.SR &= ~0x01
            self.A = (self.A >> 1) & 0xFF
            self.update_flags(self.A)

        # Unofficial NOPs
        elif opcode in [0x80, 0x82, 0x89, 0xC2, 0xE2, 0x04, 0x44, 0x64, 0x14, 0x34, 0x54, 0x74, 0xD4, 0xF4]:
            self.PC += 1
        elif opcode in [0x0C, 0x1C, 0x3C, 0x5C, 0x7C, 0xDC, 0xFC]:
            self.PC += 2
        elif opcode in [0x1A, 0x3A, 0x5A, 0x7A, 0xDA, 0xFA]:
            pass

        else:
            print(f"Unimplemented opcode: {hex(opcode)}")
            exit()

        return self._cycles

    def update_flags(self, result):
        self.SR = (self.SR & 0x7D) | ((result == 0) << 1) | (result & 0x80)

    def adc(self, value):
        carry = self.SR & 0x01
        result = self.A + value + carry
        # Carry and Overflow flags
        if self.SR & 0x08:  # Decimal mode
            if ((self.A & 0x0F) + (value & 0x0F) + carry) > 9:
                result += 6
            if result > 0x99:
                result += 0x60
                self.SR |= 0x01
            else:
                self.SR &= ~0x01
        else:  # Binary mode
            if result > 0xFF:
                self.SR |= 0x01
            else:
                self.SR &= ~0x01
        
        if ((self.A ^ result) & (value ^ result)) & 0x80:
            self.SR |= 0x40
        else:
            self.SR &= ~0x40

        self.A = result & 0xFF
        self.update_flags(self.A)

    def sbc(self, value):
        self.adc(value ^ 0xFF)

    def slo(self, addr):
        val = self.read_byte(addr)
        # ASL part
        if val & 0x80: self.SR |= 0x01 # Set Carry
        else: self.SR &= ~0x01
        val = (val << 1) & 0xFF
        self.write_byte(addr, val)
        # ORA part
        self.A |= val
        self.update_flags(self.A)

    def rra(self, addr):
        val = self.read_byte(addr)
        # ROR part
        carry = 1 if (self.SR & 0x01) else 0
        if val & 0x01: self.SR |= 0x01
        else: self.SR &= ~0x01
        val = ((val >> 1) | (carry << 7)) & 0xFF
        self.write_byte(addr, val)
        # ADC part
        self.adc(val)

    def lax(self, addr):
        val = self.read_byte(addr)
        self.A = val
        self.X = val
        self.update_flags(val)

    def sax(self, addr):
        val = self.A & self.X
        self.write_byte(addr, val)

    def dcp(self, addr):
        val = (self.read_byte(addr) - 1) & 0xFF
        self.write_byte(addr, val)
        self.compare(self.A, val)

    def isc(self, addr):
        val = (self.read_byte(addr) + 1) & 0xFF
        self.write_byte(addr, val)
        self.sbc(val)

    def rla(self, addr):
        val = self.read_byte(addr)
        # ROL part
        carry = 1 if (self.SR & 0x01) else 0
        if val & 0x80: self.SR |= 0x01
        else: self.SR &= ~0x01
        val = ((val << 1) | carry) & 0xFF
        self.write_byte(addr, val)
        # AND part
        self.A &= val
        self.update_flags(self.A)

    def sre(self, addr):
        val = self.read_byte(addr)
        # LSR part
        if val & 0x01: self.SR |= 0x01
        else: self.SR &= ~0x01
        val = (val >> 1) & 0xFF
        self.write_byte(addr, val)
        # EOR part
        self.A ^= val
        self.update_flags(self.A)