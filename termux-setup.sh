#!/data/data/com.termux/files/usr/bin/bash
# 16VITAWS on your phone: installs the same live runner that runs on the laptop, inside Termux (Android).
# One command:  curl -fsSL https://16vitaws.github.io/market-scanner/termux-setup.sh | bash
# Your Shoonya details are typed here, stay only on this phone (~/vision_live/settings.env) and are never sent anywhere except Shoonya.
# PAPER mode only unless YOU later change it yourself. Safe to run again: it updates the program and keeps your settings.
set -e
RAW="https://raw.githubusercontent.com/16VITAWS/market-scanner/main/runner"
VL="$HOME/vision_live"
echo
echo "== 16VITAWS phone setup =="
if [ ! -d /data/data/com.termux ]; then echo "This must be run inside the Termux app (install it from F-Droid)."; exit 1; fi
echo "1/5 Installing Python (a few minutes the first time)..."
pkg update -y >/dev/null 2>&1 || true
pkg install -y python curl termux-api >/dev/null
echo "2/5 Installing the small helper packages..."
pip install --quiet --disable-pip-version-check requests websocket-client pyotp logzero
mkdir -p "$VL" "$HOME/.shortcuts" "$HOME/.termux/boot"
cd "$VL"
echo "3/5 Getting the latest program..."
curl -fsSL --max-time 90 "$RAW/vision_live.py" -o vision_live.py
[ -f settings.env ] || python -c "import vision_live as v; v.load_settings()" >/dev/null 2>&1 || true
need() { grep -q "^$1=.\+" settings.env; }
if ! need SHOONYA_UID || ! need SHOONYA_CLIENT_ID || ! need SHOONYA_SECRET; then
  echo "4/5 Your 3 Shoonya details (same ones you used on the laptop). They stay on this phone only."
  read -r -p "  SHOONYA_UID: " U < /dev/tty
  read -r -p "  SHOONYA_CLIENT_ID: " C < /dev/tty
  read -r -s -p "  SHOONYA_SECRET (hidden while typing): " S < /dev/tty; echo
  V_SHOONYA_UID="$U" V_SHOONYA_CLIENT_ID="$C" V_SHOONYA_SECRET="$S" python - <<'PY'
import os, re
p = os.path.join(os.path.expanduser("~"), "vision_live", "settings.env")
s = open(p).read()
for k in ("SHOONYA_UID", "SHOONYA_CLIENT_ID", "SHOONYA_SECRET"):
    v = os.environ.get("V_" + k, "").strip()
    if v:
        s = re.sub(r"(?m)^" + k + r"=.*$", lambda m: k + "=" + v, s, count=1)
open(p, "w").write(s)
os.chmod(p, 0o600)
PY
  unset U C S
else
  echo "4/5 Shoonya details already saved - keeping them."
fi
echo "5/5 Creating the start button..."
cat > "$VL/start.sh" <<'RUN'
#!/data/data/com.termux/files/usr/bin/bash
# keeps the phone awake, refreshes the program, and restarts it by itself if it ever stops
termux-wake-lock 2>/dev/null || true
export TZ=Asia/Kolkata
cd "$HOME/vision_live"
while true; do
  curl -fsSL --max-time 40 "https://raw.githubusercontent.com/16VITAWS/market-scanner/main/runner/vision_live.py" -o vision_live.new 2>/dev/null && mv -f vision_live.new vision_live.py
  python vision_live.py
  sleep 5
done
RUN
cat > "$VL/stop.sh" <<'STOP'
#!/data/data/com.termux/files/usr/bin/bash
pkill -f "vision_live/start.sh" 2>/dev/null; pkill -f "vision_live.py" 2>/dev/null
termux-wake-unlock 2>/dev/null || true
echo "16VITAWS stopped."
STOP
cat > "$VL/go.sh" <<'GO'
#!/data/data/com.termux/files/usr/bin/bash
# start in the background (if not already running) and open the portal
if ! pgrep -f "vision_live.py" >/dev/null 2>&1; then
  nohup "$HOME/vision_live/start.sh" > "$HOME/vision_live/run.log" 2>&1 &
  sleep 6
fi
termux-open-url "https://16vitaws.github.io/market-scanner/#algo"
GO
chmod +x "$VL/start.sh" "$VL/stop.sh" "$VL/go.sh"
cp "$VL/go.sh" "$HOME/.shortcuts/16VITAWS-START"; cp "$VL/stop.sh" "$HOME/.shortcuts/16VITAWS-STOP"; chmod +x "$HOME/.shortcuts/"16VITAWS-*
printf '#!/data/data/com.termux/files/usr/bin/bash\ntermux-wake-lock\nnohup "$HOME/vision_live/start.sh" > "$HOME/vision_live/run.log" 2>&1 &\n' > "$HOME/.termux/boot/16vitaws"; chmod +x "$HOME/.termux/boot/16vitaws"
grep -q "alias vision=" "$HOME/.bashrc" 2>/dev/null || echo "alias vision='$VL/go.sh'" >> "$HOME/.bashrc"
echo
echo "Done. Starting now and opening the portal..."
"$VL/go.sh"
echo
echo "Every morning: open the 16VITAWS portal, tap 'Login to Shoonya' and log in on Shoonya's own page (you do this yourself)."
echo "To start it later: type  vision  in Termux (or use the Termux:Widget button '16VITAWS-START')."
echo "To stop it: run  ~/vision_live/stop.sh"
