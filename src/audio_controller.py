"""
System Audio Controller Module

Responsibility: Direct manipulation of Equalizer APO configuration.
Exposes a simple interface to apply EQ settings instantly.
"""

import os
import ctypes
import time
from pathlib import Path
from typing import Dict, Optional
from src.utils import setup_logger


class AudioController:
    """Controls system-wide EQ via Equalizer APO configuration."""

    def __init__(self, config_path: str, log_level: str = "INFO"):
        """Initialize audio controller.

        Args:
            config_path: Path to Equalizer APO config.txt file
            log_level: Logging level
        """
        self.config_path = Path(config_path)
        self.logger = setup_logger(__name__, log_level)
        self.current_settings = {
            'bass': 0.0, 'low_mid': 0.0, 'mid': 0.0, 'high_mid': 0.0, 'treble': 0.0
        }

        if not self.config_path.parent.exists():
            raise FileNotFoundError(
                f"Equalizer APO config directory not found: {self.config_path.parent}\n"
                f"Please ensure Equalizer APO is installed."
            )

    def apply_eq_settings(self, settings: Dict[str, float]) -> bool:
        """Apply EQ settings by writing to Equalizer APO config.

        Args:
            settings: Dictionary of EQ parameters
                Expected keys: 'bass', 'low_mid', 'mid', 'high_mid', 'treble'
                Values: Gain in dB (typically -12 to +12)

        Returns:
            True if settings applied successfully, False otherwise
        """
        try:
            config_content = self._generate_config(settings)
            self._write_config(config_content)
            self._reload_equalizer_apo()
            self.logger.info(f"Applied EQ settings: {settings}")
            self.current_settings = settings.copy()
            return True
        except Exception as e:
            self.logger.error(f"Failed to apply EQ settings: {e}")
            return False

    def _generate_config(self, settings: Dict[str, float]) -> str:
        """Generate Equalizer APO configuration string.

        Uses parametric EQ filters for precise control.
        Standard frequency mapping:
        - Bass: 60 Hz
        - Low Mid: 250 Hz
        - Mid: 1000 Hz
        - High Mid: 4000 Hz
        - Treble: 12000 Hz
        """
        freq_map = {
            'bass': 60,
            'low_mid': 250,
            'mid': 1000,
            'high_mid': 4000,
            'treble': 12000
        }

        config_lines = [
            "# EqualizerAI - Auto-generated configuration",
            "# Parametric EQ settings",
            "Preamp: 0 dB",
            ""
        ]

        for band, gain in settings.items():
            if band in freq_map:
                freq = freq_map[band]
                # Using peaking filter with Q=1.0 for musical response
                config_lines.append(
                    f"Filter: ON PK Fc {freq} Hz Gain {gain:.1f} dB Q 1.0"
                )

        return "\n".join(config_lines)

    def _write_config(self, content: str) -> None:
        """Write configuration to Equalizer APO config file."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.config_path, 'w') as f:
            f.write(content)
        self.logger.debug(f"Wrote config to {self.config_path}")

    def _reload_equalizer_apo(self) -> None:
        """Trigger Equalizer APO to reload configuration.

        Uses Windows message broadcasting to notify Equalizer APO of config changes.
        This is much faster than restarting the audio service.
        """
        try:
            # WM_APP is 0x8000, Equalizer APO listens for WM_APP + 1
            WM_APP_RELOAD = 0x8001
            HWND_BROADCAST = 0xFFFF

            # Broadcast message to all windows
            ctypes.windll.user32.PostMessageW(
                HWND_BROADCAST,
                WM_APP_RELOAD,
                0,
                0
            )
            self.logger.debug("Sent reload signal to Equalizer APO")
        except Exception as e:
            self.logger.warning(f"Failed to send reload signal: {e}")
            self.logger.info("Config written; Equalizer APO will reload automatically")

    def transition_to_eq(self, target_settings: Dict[str, float], duration: float = 0.75, steps: int = 25) -> None:
        """Smoothly transitions from current EQ to target EQ."""
        start_settings = self.current_settings.copy()
        self.logger.debug(f"Starting EQ transition from {start_settings} to {target_settings}")

        for i in range(1, steps + 1):
            fraction = i / steps
            intermediate_settings = {}
            for band in start_settings:
                start_val = start_settings.get(band, 0.0)
                target_val = target_settings.get(band, 0.0)
                intermediate_settings[band] = start_val + (target_val - start_val) * fraction

            # Apply the intermediate step without verbose logging
            config_content = self._generate_config(intermediate_settings)
            self._write_config(config_content)
            self._reload_equalizer_apo()

            time.sleep(duration / steps)

        # Apply the final settings to ensure accuracy and update the state
        self.apply_eq_settings(target_settings)

    def reset_eq(self) -> bool:
        """Reset EQ to flat (all bands at 0 dB).

        Returns:
            True if reset successful
        """
        flat_settings = {
            'bass': 0.0,
            'low_mid': 0.0,
            'mid': 0.0,
            'high_mid': 0.0,
            'treble': 0.0
        }
        self.transition_to_eq(flat_settings, duration=1.0) # Use a slightly longer fade for resets
        self.logger.info("Smoothly reset EQ to flat.")
        return True


# Quick test function
if __name__ == "__main__":
    # Example usage
    controller = AudioController(
        config_path="C:\\Program Files\\EqualizerAPO\\config\\config.txt",
        log_level="DEBUG"
    )

    # Test settings
    test_settings = {
        'bass': 3.0,
        'low_mid': 1.5,
        'mid': 0.0,
        'high_mid': -1.0,
        'treble': 2.0
    }

    print("Applying test EQ settings...")
    controller.apply_eq_settings(test_settings)

    import time
    time.sleep(2)

    print("Resetting EQ to flat...")
    controller.reset_eq()
