"""Bad: sleeps past the test timeout. The sleep is in a child process, so killing only the parent is not enough."""
import subprocess
import sys

subprocess.run([sys.executable, "-c", "import time; time.sleep(60)"])
