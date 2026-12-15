import sys
import cv2

from .faces import setup

sys.stdout.reconfigure(errors="backslashreplace")
if sys.argv[1:] == ["setup"]:
    try:
        setup()
    except (OSError, ValueError, cv2.error) as exc:
        sys.exit(f"YuNet setup failed. Check network access and installed versions. {exc}")
else:
    from .cli import main
    sys.exit(main())
