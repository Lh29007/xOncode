#!/data/data/com.termux/files/usr/bin/sh
# Install xOncode on Termux (Android, armv7 or arm64). Uses only the Python
# standard library, so no compiler or wheel is needed.
set -eu

echo "[1/3] Packages Termux"
pkg install -y python git

echo "[2/3] Commande xoncode dans ~/bin"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
chmod +x "$HERE/bin/xoncode"
mkdir -p "$HOME/bin"
# A small wrapper with the absolute path, instead of a symlink: it keeps working
# wherever the repository is, and cannot be confused by how it is called.
cat > "$HOME/bin/xoncode" <<EOF
#!/data/data/com.termux/files/usr/bin/sh
exec "$HERE/bin/xoncode" "\$@"
EOF
chmod +x "$HOME/bin/xoncode"
case ":$PATH:" in
  *":$HOME/bin:"*) ;;
  *) echo "Ajoute ceci à ~/.bashrc : export PATH=\"\$HOME/bin:\$PATH\"" ;;
esac

echo "[3/3] Vérification (chaque test est limité à 15 secondes)"
if command -v timeout >/dev/null 2>&1; then LIMIT="timeout 15"; else LIMIT=""; fi
$LIMIT python3 -c 'import platform, sys; print("Python", sys.version.split()[0], "sur", platform.machine())' \
  || echo "  ! python3 ne répond pas"
if $LIMIT "$HOME/bin/xoncode" --version; then
  echo "OK. Lance : xoncode setup   puis   xoncode"
else
  echo "  ! xoncode ne répond pas. Envoie la sortie de : xoncode doctor"
  echo "    (ou : $LIMIT python3 -c 'import xoncode' depuis $HERE)"
fi
