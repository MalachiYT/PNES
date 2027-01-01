class Cartridge:
    def __init__(self, rom_path):
        with open(rom_path, "rb") as f:
            data = f.read()

        if data[:4] != b"NES\x1a":
            raise ValueError("Not a valid iNES ROM file")

        # Parse header
        self.prg_rom_banks = data[4]           # number of 16KB PRG banks
        self.prg_rom_size = self.prg_rom_banks * 16384
        self.chr_rom_size = data[5] * 8192     # 8KB CHR units
        self.mirroring = 1 if data[6] & 1 else 0  # 0: horizontal, 1: vertical
        self.mapper = ((data[6] >> 4) & 0x0F) | (data[7] & 0xF0)

        # Load PRG and CHR ROM
        prg_start = 16
        if data[6] & 0x04:  # trainer present
            prg_start += 512
        chr_start = prg_start + self.prg_rom_size
        self.prg_rom = data[prg_start : prg_start + self.prg_rom_size]
        self.chr_rom = data[chr_start : chr_start + self.chr_rom_size]

        # PRG bank switching state (UxROM, mapper 2)
        self.bank_select = 0

        # 8KB PRG RAM for $6000-$7FFF
        self.prg_ram = bytearray(0x2000)

    def load_to_memory(self, cpu):
        """Compatibility shim: the memory bus reads from the cartridge
        directly, so nothing needs to be copied into CPU memory."""
        self.bank_select = 0

    def _prg_bank_offset(self, bank):
        if self.prg_rom_banks == 0:
            return 0
        # UxROM: bank select register is typically masked to the available banks
        bank %= self.prg_rom_banks
        return bank * 0x4000

    def cpu_read(self, address):
        """Read from the cartridge address space ($4020-$FFFF)."""
        address &= 0xFFFF
        if 0x6000 <= address < 0x8000:
            return self.prg_ram[address - 0x6000]
        if address >= 0xC000:
            # $C000-$FFFF: fixed to the last 16KB bank for UxROM
            last_bank = max(self.prg_rom_banks - 1, 0)
            offset = last_bank * 0x4000 + (address - 0xC000)
            if offset < len(self.prg_rom):
                return self.prg_rom[offset]
            return 0
        if address >= 0x8000:
            # $8000-$BFFF: switchable 16KB bank
            offset = self._prg_bank_offset(self.bank_select) + (address - 0x8000)
            if offset < len(self.prg_rom):
                return self.prg_rom[offset]
            return 0
        return 0

    def cpu_write(self, address, value):
        """Write to the cartridge address space ($4020-$FFFF)."""
        address &= 0xFFFF
        value &= 0xFF
        if 0x6000 <= address < 0x8000:
            self.prg_ram[address - 0x6000] = value
        elif address >= 0x8000:
            if self.mapper == 2:
                # UxROM: any write to $8000-$FFFF selects the bank at $8000
                # (bus conflicts are ignored for simplicity)
                if self.prg_rom_banks:
                    self.bank_select = value % self.prg_rom_banks
