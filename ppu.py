import pygame
import numpy as np
from numba import jit

class PPU:
    def __init__(self, cartridge, screen):
        self.cartridge = cartridge
        self.screen = screen
        self.vram = np.zeros(0x800, dtype=np.uint8)  # 2KB VRAM for nametables
        self.palette_ram = np.zeros(32, dtype=np.uint8)
        self.framebuffer = np.zeros((256, 240, 3), dtype=np.uint8)
        self.nmi = False
        self.cpu = None

        # PPU Registers
        self.ppuctrl = 0x00
        self.ppumask = 0x00
        self.ppustatus = 0x00
        self.oam_addr = 0x00
        self.oam_data = np.zeros(256, dtype=np.uint8)

        # Scrolling and VRAM access
        self.vram_addr = 0x0000
        self.temp_vram_addr = 0x0000
        self.fine_x_scroll = 0
        self.write_toggle = 0
        self.ppudata_buffer = 0
        self.register_latch = 0
        self.sprite_zero_read_this_frame = False

        self.palette = np.array([
            (84, 84, 84), (0, 30, 116), (8, 16, 144), (48, 0, 136), (68, 0, 100), (92, 0, 48), (84, 4, 0), (60, 24, 0), (32, 42, 0), (8, 58, 0), (0, 64, 0), (0, 60, 0), (0, 50, 60), (0, 0, 0), (0, 0, 0), (0, 0, 0),
            (152, 150, 152), (8, 76, 196), (48, 50, 236), (92, 30, 228), (136, 20, 176), (160, 20, 100), (152, 34, 32), (120, 60, 0), (84, 90, 0), (40, 114, 0), (8, 124, 0), (0, 118, 40), (0, 102, 120), (0, 0, 0), (0, 0, 0), (0, 0, 0),
            (236, 238, 236), (76, 154, 236), (124, 124, 236), (176, 98, 236), (228, 84, 236), (236, 88, 180), (236, 106, 100), (212, 136, 32), (160, 170, 0), (116, 196, 0), (76, 208, 32), (56, 204, 108), (56, 180, 220), (60, 60, 60), (0, 0, 0), (0, 0, 0),
            (236, 238, 236), (168, 204, 236), (188, 188, 236), (212, 178, 236), (236, 174, 236), (236, 174, 212), (236, 180, 176), (228, 196, 144), (204, 210, 120), (180, 222, 120), (168, 226, 144), (152, 226, 180), (160, 214, 228), (160, 162, 160), (0, 0, 0), (0, 0, 0)
        ], dtype=np.uint8)

        # CHR memory: CHR ROM if present, otherwise 8KB of CHR RAM
        if len(self.cartridge.chr_rom) > 0:
            self.chr_rom = np.frombuffer(self.cartridge.chr_rom, dtype=np.uint8).copy()
        else:
            self.chr_rom = np.zeros(0x2000, dtype=np.uint8)

    def connect_cpu(self, cpu):
        self.cpu = cpu

    def read_register(self, addr):
        if addr == 0x2002: # PPUSTATUS
            status = (self.ppustatus & 0xE0) | (self.register_latch & 0x1F)
            self.ppustatus &= ~0x80 # Clear VBlank flag
            self.write_toggle = 0
            # A more intelligent hack to prevent freezing. If rendering is on, and we
            # haven't reported a hit this frame yet, report one. This allows game
            # logic that waits for the flag to be clear, then set, to proceed.
            if (self.ppumask & 0x18) and not self.sprite_zero_read_this_frame:
                status |= 0x40
                self.sprite_zero_read_this_frame = True
            return status
        elif addr == 0x2004: # OAMDATA
            return self.oam_data[self.oam_addr]
        elif addr == 0x2007: # PPUDATA
            data = self.read_vram(self.vram_addr)
            if self.vram_addr % 0x4000 < 0x3F00:
                buffered_data = self.ppudata_buffer
                self.ppudata_buffer = data
                data = buffered_data
            else:
                self.ppudata_buffer = self.read_vram(self.vram_addr - 0x1000)

            if self.ppuctrl & 0x04:
                self.vram_addr += 32
            else:
                self.vram_addr += 1
            return data
        return 0

    def write_register(self, addr, data):
        self.register_latch = data
        # print(f"PPU: Writing to register {hex(addr)} with data {hex(data)}")
        if addr == 0x2000: # PPUCTRL
            old_nmi = self.ppuctrl & 0x80
            self.ppuctrl = data
            self.temp_vram_addr = (self.temp_vram_addr & 0xF3FF) | ((data & 0x03) << 10)
            # Trigger NMI immediately if enabled during VBlank
            if not old_nmi and (data & 0x80) and (self.ppustatus & 0x80):
                if self.cpu: self.cpu.nmi()
        elif addr == 0x2001: # PPUMASK
            self.ppumask = data
        elif addr == 0x2003: # OAMADDR
            self.oam_addr = data
        elif addr == 0x2004: # OAMDATA
            self.oam_data[self.oam_addr] = data
            self.oam_addr = (self.oam_addr + 1) & 0xFF
        elif addr == 0x2005: # PPUSCROLL
            if self.write_toggle == 0:
                self.temp_vram_addr = (self.temp_vram_addr & 0xFFE0) | (data >> 3)
                self.fine_x_scroll = data & 0x07
                self.write_toggle = 1
            else:
                self.temp_vram_addr = (self.temp_vram_addr & 0x8C1F) | ((data & 0xF8) << 2) | ((data & 0x07) << 12)
                self.write_toggle = 0
        elif addr == 0x2006: # PPUADDR
            if self.write_toggle == 0:
                self.temp_vram_addr = (self.temp_vram_addr & 0x00FF) | ((data & 0x3F) << 8)
                self.write_toggle = 1
            else:
                self.temp_vram_addr = (self.temp_vram_addr & 0xFF00) | data
                self.vram_addr = self.temp_vram_addr
                self.write_toggle = 0
        elif addr == 0x2007: # PPUDATA
            self.write_vram(self.vram_addr, data)
            if self.ppuctrl & 0x04:
                self.vram_addr += 32
            else:
                self.vram_addr += 1
    
    def read_vram(self, addr):
        addr &= 0x3FFF
        if addr >= 0x3000 and addr < 0x3F00:
            addr -= 0x1000

        if addr < 0x2000:
            # Pattern tables (CHR ROM or CHR RAM)
            return int(self.chr_rom[addr])
        if 0x2000 <= addr <= 0x3EFF:
            # Nametable mirroring
            if self.cartridge.mirroring == 0:  # Horizontal
                if addr < 0x2800:
                    return self.vram[addr & 0x3FF]
                else:
                    return self.vram[(addr & 0x3FF) + 0x400]
            else:  # Vertical
                if (addr >= 0x2400 and addr < 0x2800) or addr >= 0x2C00:
                    return self.vram[(addr & 0x3FF) + 0x400]
                else:
                    return self.vram[addr & 0x3FF]
        elif 0x3F00 <= addr <= 0x3FFF:
            # Palette RAM
            addr &= 0x1F
            if addr >= 0x10 and addr % 4 == 0:
                addr -= 0x10
            return self.palette_ram[addr]
        return 0
    
    def write_vram(self, addr, data):
        addr &= 0x3FFF
        if addr >= 0x3000 and addr < 0x3F00:
            addr -= 0x1000

        if addr < 0x2000:
            # Pattern tables (writable only when using CHR RAM)
            if len(self.cartridge.chr_rom) == 0:
                self.chr_rom[addr] = data
        elif 0x2000 <= addr <= 0x3EFF:
            # Nametable mirroring
            if self.cartridge.mirroring == 0:  # Horizontal
                if addr < 0x2800:
                    self.vram[addr & 0x3FF] = data
                else:
                    self.vram[(addr & 0x3FF) + 0x400] = data
            else:  # Vertical
                if (addr >= 0x2400 and addr < 0x2800) or addr >= 0x2C00:
                    self.vram[(addr & 0x3FF) + 0x400] = data
                else:
                    self.vram[addr & 0x3FF] = data
        elif 0x3F00 <= addr <= 0x3FFF:
            # Palette RAM
            # print(f"PPU: Writing to palette RAM at {hex(addr)} with data {hex(data)}")
            addr &= 0x1F
            if addr >= 0x10 and addr % 4 == 0:
                addr -= 0x10
            self.palette_ram[addr] = data

    def render_background(self):
        _render_background_jit(self.framebuffer, self.vram, self.chr_rom, self.palette, self.palette_ram, self.ppuctrl, self.cartridge.mirroring)

    def render_sprites(self):
        _render_sprites_jit(self.framebuffer, self.oam_data, self.chr_rom, self.palette, self.palette_ram, self.ppuctrl, self.cartridge.mirroring, self.vram)

    def update_display(self):
        # Render the frame
        self.framebuffer[:] = 0 # Clear framebuffer

        self.render_background()
        self.render_sprites()
        self.ppustatus |= 0x80 # Set VBlank flag
        if (self.ppuctrl & 0x80) and self.cpu:
            self.cpu.nmi()

        pygame.surfarray.pixels3d(self.screen)[:] = self.framebuffer
        self.sprite_zero_read_this_frame = False # Reset for next frame

@jit(nopython=True, fastmath=True)
def _read_vram_jit(addr, vram, palette_ram, mirroring):
    addr &= 0x3FFF
    if addr >= 0x3000 and addr < 0x3F00:
        addr -= 0x1000

    if 0x2000 <= addr <= 0x3EFF:
        if mirroring == 0:  # Horizontal
            if addr < 0x2800:
                return vram[addr & 0x3FF]
            else:
                return vram[(addr & 0x3FF) + 0x400]
        else:  # Vertical
            if (addr >= 0x2400 and addr < 0x2800) or addr >= 0x2C00:
                return vram[(addr & 0x3FF) + 0x400]
            else:
                return vram[addr & 0x3FF]
    elif 0x3F00 <= addr <= 0x3FFF:
        addr &= 0x1F
        if addr >= 0x10 and addr % 4 == 0:
            addr -= 0x10
        return palette_ram[addr]
    return 0

@jit(nopython=True, fastmath=True)
def _render_background_jit(framebuffer, vram, chr_rom, palette, palette_ram, ppuctrl, mirroring):
    nametable_base = 0x2000 | (((ppuctrl >> 0) & 1) << 10) | (((ppuctrl >> 1) & 1) << 11)
    pattern_table_base = 0x1000 if (ppuctrl & 0x10) else 0x0000

    for tile_y in range(30):
        for tile_x in range(32):
            tile_idx = _read_vram_jit(nametable_base + tile_y * 32 + tile_x, vram, palette_ram, mirroring)

            start_addr = pattern_table_base + tile_idx * 16
            if start_addr + 16 > len(chr_rom): continue
            tile_data = chr_rom[start_addr : start_addr + 16]

            attr_table_base = nametable_base + 0x3C0
            attr_byte = _read_vram_jit(attr_table_base + (tile_y // 4) * 8 + (tile_x // 4), vram, palette_ram, mirroring)
            shift = ((tile_y % 4) // 2) * 4 + ((tile_x % 4) // 2) * 2
            palette_idx = (attr_byte >> shift) & 0x03

            for y in range(8):
                lsb = tile_data[y]
                msb = tile_data[y+8]
                for x in range(8):
                    color_idx_ptr = ((msb >> (7 - x)) & 1) << 1 | ((lsb >> (7 - x)) & 1)
                    
                    if color_idx_ptr == 0:
                        color_idx = _read_vram_jit(0x3F00, vram, palette_ram, mirroring)
                    else:
                        palette_addr = 0x3F01 + (palette_idx * 4) + color_idx_ptr - 1
                        color_idx = _read_vram_jit(palette_addr, vram, palette_ram, mirroring)
                    
                    color = palette[color_idx]

                    px_x = tile_x * 8 + x
                    px_y = tile_y * 8 + y
                    if px_x < 256 and px_y < 240:
                        framebuffer[px_x, px_y] = color

@jit(nopython=True, fastmath=True)
def _render_sprites_jit(framebuffer, oam_data, chr_rom, palette, palette_ram, ppuctrl, mirroring, vram):
    sprite_size = 16 if (ppuctrl & 0x20) else 8
    pattern_table_base = 0x1000 if (ppuctrl & 0x08) else 0x0000

    for i in range(63, -1, -1):
        y = oam_data[i*4]
        tile_idx = oam_data[i*4+1]
        attr = oam_data[i*4+2]
        x = oam_data[i*4+3]
        y = y + 1
        
        if y >= 240: continue
        
        if sprite_size == 8:
            start_addr = pattern_table_base + tile_idx * 16
            if start_addr + 16 > len(chr_rom): continue
            tile_data = chr_rom[start_addr : start_addr + 16]
            
            flip_h = attr & 0x40
            flip_v = attr & 0x80
            sprite_palette = attr & 0x03
            
            for dy in range(8):
                if y + dy >= 240: continue
                row = 7 - dy if flip_v else dy
                lsb = tile_data[row]
                msb = tile_data[row + 8]
                
                for dx in range(8):
                    if x + dx >= 256: continue
                    col = 7 - dx if flip_h else dx
                    val = ((msb >> (7-col)) & 1) << 1 | ((lsb >> (7-col)) & 1)
                    
                    if val == 0: continue
                    
                    color_addr = 0x3F10 + (sprite_palette * 4) + val
                    color_idx = _read_vram_jit(color_addr, vram, palette_ram, mirroring)
                    framebuffer[x+dx, y+dy] = palette[color_idx]