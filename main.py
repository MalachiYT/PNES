import time
import numpy as np
import pygame
from cpu import CPU
from ppu import PPU
from cartridge import Cartridge
from memory import Memory
from apu import APU

CPU_FREQ = 1789773.0
FPS = 60
SAMPLE_RATE = 44100

def main():
    # Initialize Pygame (with mixer for audio)
    pygame.mixer.pre_init(SAMPLE_RATE, -16, 2, 512)
    pygame.init()
    screen = pygame.display.set_mode((256 * 3, 240 * 3)) # Scaled up for better viewing
    nes_screen = pygame.Surface((256, 240), depth=32)
    pygame.display.set_caption("NES Emu")

    audio_ok = pygame.mixer.get_init() is not None
    audio_channel = pygame.mixer.Channel(0) if audio_ok else None
    if audio_ok:
        pygame.mixer.set_num_channels(8)

    # Initialize components
    cpu = CPU()
    apu = APU(SAMPLE_RATE)
    cartridge = Cartridge("game.nes")  # Replace with your ROM
    ppu = PPU(cartridge, nes_screen)
    memory = Memory(cpu, ppu, apu)

    # Connect PPU to CPU
    cpu.connect_ppu(ppu)
    ppu.connect_cpu(cpu)
    cpu.connect_bus(memory)

    # Load ROM into CPU memory
    cartridge.load_to_memory(cpu)
    cpu.reset()

    # Main loop
    running = True
    clock = pygame.time.Clock()
    cycles_per_frame = CPU_FREQ / FPS
    cycle_debt = 0.0
    last_sound = None
    last_time = time.perf_counter()

    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

        # Handle Input
        keys = pygame.key.get_pressed()
        buttons = [
            1 if keys[pygame.K_z] else 0,      # A
            1 if keys[pygame.K_x] else 0,      # B
            1 if keys[pygame.K_RSHIFT] or keys[pygame.K_LSHIFT] else 0, # Select
            1 if keys[pygame.K_RETURN] else 0, # Start
            1 if keys[pygame.K_UP] else 0,     # Up
            1 if keys[pygame.K_DOWN] else 0,   # Down
            1 if keys[pygame.K_LEFT] else 0,   # Left
            1 if keys[pygame.K_RIGHT] else 0,  # Right
        ]
        memory.update_controller(buttons)

        # Emulate one frame worth of CPU cycles, clocking the APU as we go
        try:
            cycle_debt += cycles_per_frame
            while cycle_debt > 0:
                cycles = cpu.execute()
                apu.step(cycles)
                cycle_debt -= cycles
        except Exception as e:
            print(f"An error occurred: {e}")
            running = False

        # Update PPU
        ppu.update_display()

        # Play buffered audio for this frame
        now = time.perf_counter()
        elapsed = now - last_time
        last_time = now
        if audio_ok and audio_channel is not None:
            samples = apu.take_samples()
            if len(samples):
                src = samples[:, 0].astype(np.float32)
                # Match playback length to real elapsed time so audio stays
                # continuous even if emulation runs slower than 60 FPS
                # (audio is time-stretched together with the slow-motion game).
                target_len = int(elapsed * SAMPLE_RATE)
                target_len = max(min(target_len, len(src) * 16, SAMPLE_RATE // 2), 1)
                if target_len != len(src):
                    x_old = np.linspace(0.0, 1.0, len(src), endpoint=False)
                    x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
                    mono = np.interp(x_new, x_old, src).astype(np.int16)
                else:
                    mono = src.astype(np.int16)
                stereo = np.empty((target_len, 2), dtype=np.int16)
                stereo[:, 0] = mono
                stereo[:, 1] = mono
                last_sound = pygame.mixer.Sound(buffer=stereo.tobytes())
                if audio_channel.get_busy():
                    if audio_channel.get_queue() is None:
                        audio_channel.queue(last_sound)
                else:
                    audio_channel.play(last_sound)

        # Scale and draw the NES screen to the main window
        pygame.transform.scale(nes_screen, (256 * 3, 240 * 3), screen)
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()

if __name__ == "__main__":
    main()
