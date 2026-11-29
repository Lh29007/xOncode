#!/data/data/com.termux/files/usr/bin/sh
# Install xOncode on Termux (Android, armv7 or arm64). Uses only the Python
# standard library, so no compiler or wheel is needed.
set -eu

echo "[1/3] Packages Termux"
pkg install -y python git

echo "[2/3] Lien vers la commande xoncode"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
chmod +x "$HERE/bin/xoncode"
mkdir -p "$HOME/bin"
ln -sf "$HERE/bin/xoncode" "$HOME/bin/xoncode"
case ":$PATH:" in
  *":$HOME/bin:"*) ;;
  *) echo "Ajoute ceci à ~/.bashrc : export PATH=\"\$HOME/bin:\$PATH\"" ;;
esac

echo "[3/3] Vérification"
python3 -c 'import platform, sys; print("Python", sys.version.split()[0], "sur", platform.machine())'
"$HERE/bin/xoncode" --version
echo "OK. Lance : xoncode setup   puis   xoncode"
