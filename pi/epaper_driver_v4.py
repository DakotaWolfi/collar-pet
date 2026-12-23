from pathlib import Path
import sys

_LIB = Path(__file__).resolve().parent / "lib"
if str(_LIB) not in sys.path:
    sys.path.insert(0, str(_LIB))

from waveshare_epd import epd2in13_V4 as _drv

class EPD(_drv.EPD):
    """CollarPet adapter for Waveshare 2.13 V4."""
    DRIVER_NAME = "V4"

    def displayPartial(self, image, previous=None):
        """Quick refresh. Call init() first.

        The controller only drives pixels that differ between its two memories:
        0x24 (new picture) and 0x26 (previous picture). It does not copy one to the
        other, so without writing 0x26 a pixel that went white, black, white was
        left black: heavy ghosting. There is no second reset here either, because
        it would undo the temperature sensor and source settings from init().
        """
        if previous is None:                               # collarpet.py before 9.10.2
            return super().displayPartial(image)
        self.send_command(0x3C); self.send_data(0x80)      # keep the border still
        for memory, picture in ((0x26, previous), (0x24, image)):
            self.SetWindow(0, 0, self.width - 1, self.height - 1)
            self.SetCursor(0, 0)
            self.send_command(memory); self.send_data2(picture)
        self.TurnOnDisplayPart()
