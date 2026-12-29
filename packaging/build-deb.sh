#!/usr/bin/env bash
# Build the ttt .deb from the committed tree of this repository.
#
#   packaging/build-deb.sh OUTDIR
#
# Prints one line, "<sha256>  <path>", and leaves OUTDIR/ttt_<VERSION>_all.deb.
# The file is written under a dot name and renamed at the end, so a partial file is
# never taken for a package. On any failure OUTDIR is left as it was.
#
#   VERSION = <VERSION file>+git<YYYYMMDDHHMM of HEAD's commit time, UTC>.<7-char sha>-1homelab1
# so a newer commit compares higher under dpkg. The same commit gives the same bytes.
#
# Layout: /usr/lib/ttt/{bin,share,examples,docs/tutorial.md}, /usr/bin/ttt as a relative link into it,
# the licence under /usr/share/doc/ttt (README.md names its author and a clone URL: left out). No maintainer scripts.
# ttt finds its files through `readlink -f`, and runs on the system python3. It
# writes nothing beside its own files, so the folder can be root-owned.
#
# Left out: launcher/, wine/, litinf/, deploy/, the rest of docs/ (only docs/tutorial.md ships, for `ttt tutorial`), tests/ and the workstation or
# daemon scripts in bin/ (see EXCLUDE below). They are not part of the command line tool.
#
# Environment: TTT_DEB_MAINTAINER sets the Maintainer line (not empty, one line).
# Needs git, dpkg-deb, python3 and tar. Refuses a checkout with any change, untracked files too.
set -euo pipefail

die() { echo "build-deb.sh: $*" >&2; exit 1; }

[ $# -eq 1 ] || die "usage: build-deb.sh OUTDIR"
outdir=$1
[ -d "$outdir" ] || die "no such folder: $outdir"
outdir=$(cd "$outdir" && pwd)
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
git -C "$repo" rev-parse --show-toplevel >/dev/null 2>&1 || die "not a git checkout: $repo"
[ -z "$(git -C "$repo" status --porcelain)" ] || die "dirty checkout (commit or remove the changes): $repo"

export LC_ALL=C TZ=UTC
umask 022

# Scripts of the workstation and its daemons: not the command line tool. device-watch.sh
# writes its log and pid beside itself; the others set up a device or a launcher.
EXCLUDE=(device-watch.sh pick-device-ip.sh woollamad-run.sh tiiny-embedder-watchdog.sh
         tiiny-import-model.sh tiiny-unlock.sh tiiny-device resolve-device-ip.py discover.py)
pathspec=(bin share examples/duckeye-card.md docs/tutorial.md)

base=$(git -C "$repo" show HEAD:VERSION | tr -d '[:space:]')
[[ $base =~ ^[0-9]+(\.[0-9]+)*$ ]] || die "VERSION is not a dotted number: '$base'"
ctime=$(git -C "$repo" log -1 --format=%ct HEAD)
sha=$(git -C "$repo" rev-parse HEAD); sha=${sha:0:7}
version=$base+git$(date -u -d "@$ctime" +%Y%m%d%H%M).$sha-1homelab1
# The Python floor is the one bin/pysafe.sh enforces; the package says the same.
floor=$(git -C "$repo" show HEAD:bin/pysafe.sh | sed -n 's/.*version_info < (\([0-9]*\), \([0-9]*\)).*/\1.\2/p')
[[ $floor =~ ^[0-9]+\.[0-9]+$ ]] || die "cannot read the Python floor from bin/pysafe.sh"
maintainer=${TTT_DEB_MAINTAINER-ttt packagers <noreply@example.invalid>}
[ -n "$maintainer" ] && [[ $maintainer != *[$'\n\r']* ]] || die "TTT_DEB_MAINTAINER is empty or holds a newline or carriage return"

final=$outdir/ttt_${version}_all.deb
partial=$outdir/.ttt_${version}_all.deb
work=$(mktemp -d)
trap 'rm -rf "$work"; rm -f "$partial"' EXIT
export SOURCE_DATE_EPOCH=$ctime   # an outer value must not change the bytes

pkg=$work/pkg lib=$work/pkg/usr/lib/ttt doc=$work/pkg/usr/share/doc/ttt
install -d -m 0755 "$lib" "$doc" "$pkg/usr/bin" "$pkg/DEBIAN"
git -C "$repo" archive HEAD -- "${pathspec[@]}" | tar -x --no-same-owner --no-same-permissions -C "$lib" \
  || die "git archive failed"
for f in "${EXCLUDE[@]}"; do rm -f "$lib/bin/$f"; done
# Modes: 0755 where the source is executable, else 0644; folders 0755.
exec_list=$(git -C "$repo" ls-tree -r HEAD -- "${pathspec[@]}" | awk '$1=="100755"{print $4}')
find "$lib" -type d -exec chmod 0755 {} +
find "$lib" -type f -exec chmod 0644 {} +
while IFS= read -r rel; do [ -e "$lib/$rel" ] && chmod 0755 "$lib/$rel"; done <<<"$exec_list" || true
git -C "$repo" show HEAD:LICENSE > "$doc/copyright"
chmod 0644 "$doc/copyright"
ln -s ../lib/ttt/bin/ttt "$pkg/usr/bin/ttt"
[ -x "$lib/bin/ttt" ] || die "bin/ttt is missing or not executable in the commit"

# md5sums, sorted, for the regular files only.
(cd "$pkg" && find usr -type f -print0 | sort -z | xargs -0 md5sum) > "$pkg/DEBIAN/md5sums"
chmod 0644 "$pkg/DEBIAN/md5sums"

# Installed-Size from the file sizes only (du counts disk blocks, which differ by host):
# each regular file rounded up to 1 KiB (an empty file is 0), plus 1 for each folder and link, DEBIAN not counted.
installed=$(find "$pkg" -path "$pkg/DEBIAN" -prune -o \( -type f -printf 'f %s\n' -o -printf 'o 0\n' \) \
  | awk '{ n += ($1 == "f") ? int(($2 + 1023) / 1024) : 1 } END { print n + 0 }')
cat > "$pkg/DEBIAN/control" <<CTL
Package: ttt
Version: $version
Architecture: all
Maintainer: $maintainer
Installed-Size: $installed
Depends: bash, python3 (>= $floor)
Recommends: curl
Suggests: ffmpeg, zenity, python3-tk, python3-rich, python3-markdown, python3-pil, chafa
Section: utils
Priority: optional
Description: Task commands for a Tiiny Pocket device
 ttt adds ask, code, review, image, ocr, say, asr and more to the vendor tiiny
 command line. This package is the core: bash and python3 are enough. It runs on
 any CPU that Debian or Ubuntu supports.
 .
 Some commands need a part that is not installed with it, and say so with exit 3:
 the vendor tiiny CLI (not packaged here), fastmcp, lackpy and squackit for agent
 mode, ffmpeg for audio, zenity or python3-tk for windows.
CTL
chmod 0644 "$pkg/DEBIAN/control"

# Same commit, same bytes: every member gets the commit time.
find "$pkg" -exec touch -h -d "@$ctime" {} +
dpkg-deb --root-owner-group -Zxz --threads-max=1 --build "$pkg" "$partial" >/dev/null
mv "$partial" "$final"
echo "$(sha256sum "$final" | cut -d' ' -f1)  $final"
