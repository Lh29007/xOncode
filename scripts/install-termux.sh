#!/data/data/com.termux/files/usr/bin/sh
# Install xOncode on Termux (Android, armv7 or arm64). Standard library only.
#
# The command ~/bin/xoncode calls `python3` on bin/xoncode.py with an absolute
# path. It does not use a symlink and does not rely on /usr/bin/env, which
# Termux does not always provide.
set -eu

HERE="$(cd "$(dirname "$0")/.." && pwd)"
LIMIT=""
if command -v timeout >/dev/null 2>&1; then LIMIT="timeout 15"; fi

echo "[1/3] Packages Termux"
pkg install -y python git

echo "[2/3] Commande xoncode dans ~/bin"
mkdir -p "$HOME/bin"
cat > "$HOME/bin/xoncode" <<EOF
#!/data/data/com.termux/files/usr/bin/sh
exec python3 "$HERE/bin/xoncode.py" "\$@"
EOF
chmod +x "$HOME/bin/xoncode"
case ":$PATH:" in
  *":$HOME/bin:"*) ;;
  *) echo "Ajoute ceci à ~/.bashrc : export PATH=\"\$HOME/bin:\$PATH\"" ;;
esac

echo "[3/3] Vérification (chaque test est limité à 15 secondes)"
$LIMIT python3 -c 'import platform, sys; print("Python", sys.version.split()[0], "sur", platform.machine())' \
  || echo "  ! python3 ne répond pas"
if $LIMIT python3 "$HERE/bin/xoncode.py" --version; then
  echo "OK. Lance : xoncode setup   puis   xoncode"
else
  echo "  ! xoncode ne répond pas. Envoie la sortie de : python3 $HERE/bin/xoncode.py doctor"
fi
