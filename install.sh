#!/data/data/com.termux/files/usr/bin/sh
# Réinstallation complète de xOncode sur Termux, en une commande :
#
#   curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh
#
# Supprime l'ancien code et la commande ~/bin/xoncode, clone le dépôt, puis lance
# scripts/install-termux.sh. La configuration (clés API) et les sessions sont
# conservées, sauf avec --purge :
#
#   curl -fsSL https://raw.githubusercontent.com/Lh29007/xOncode/main/install.sh | sh -s -- --purge
set -eu

# Leave the current directory first: it may be the install folder that is about
# to be deleted, and a deleted working directory breaks sh and git.
cd "$HOME"

REPO="${XONCODE_REPO:-https://github.com/Lh29007/xOncode}"
DIR="${XONCODE_DIR:-$HOME/xOncode}"
PURGE=0
if [ "${1:-}" = "--purge" ]; then PURGE=1; fi

case "$DIR" in
  ""|"/"|"$HOME") echo "Dossier d'installation invalide : $DIR"; exit 1 ;;
esac

echo "[1/4] Suppression de l'ancienne installation"
rm -rf "$DIR" "$HOME/bin/xoncode"
if [ "$PURGE" = 1 ]; then
  rm -rf "$HOME/.config/xoncode" "$HOME/.local/state/xoncode"
  echo "  configuration et sessions supprimées"
else
  echo "  configuration et sessions conservées"
fi

echo "[2/4] Git"
if ! command -v git >/dev/null 2>&1; then
  pkg install -y git
fi

echo "[3/4] Clonage de $REPO"
git clone --depth 1 "$REPO" "$DIR"

echo "[4/4] Installation"
sh "$DIR/scripts/install-termux.sh"

echo ""
echo "Terminé. Lance : xoncode setup   puis   xoncode"
