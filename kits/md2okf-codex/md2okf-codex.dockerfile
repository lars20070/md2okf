# Content recipe for md2okf-codex.yaml beside it. The result is a mixin: one
# overlay layer that lands on the codex workload's filesystem, so it carries
# only what this kit adds. Package installs are not here: they run as install
# hooks against the workload's own package database (see the descriptor).
#
# The one thing under /home is an empty, agent-owned ~/.codex. md2okf mounts
# its sessions directory at ~/.codex/sessions, and a runtime that has to
# create a mount target's missing parent creates it as root -- after which
# the workload's install hook, which runs as the agent, could not write
# ~/.codex/config.toml. Shipping the directory keeps it the agent's. A mixin's
# directory entries replace the base's, owner included, so /home stays root's
# and /home/agent the agent's (kit-tck checks both).

# The two pinned release binaries, downloaded and checksummed in a throwaway
# stage, so neither Debian nor curl ends up in the mixin. Pinning the digests
# here, rather than reading each release's checksums file, means a re-uploaded
# asset fails the build too. Identical in kits/md2okf-claude and kits/md2okf-pi.
FROM debian:trixie-slim AS fetch
ARG TARGETARCH
RUN apt-get update \
	&& apt-get install -y --no-install-recommends ca-certificates curl \
	&& rm -rf /var/lib/apt/lists/*
RUN <<'FETCH'
set -eu
case "${TARGETARCH}" in
amd64)
	mq_target=x86_64-unknown-linux-gnu
	mq_sha256=ed1519cd8ee8f95c8c99a4ca85f0341a1fde71206df3fa6e35f71d95f95190a2
	okfctl_sha256=5f83624d960da95b53d1d38ab3f8d74b5a3246f1654f7e57c055aa5abef5efc4
	;;
arm64)
	mq_target=aarch64-unknown-linux-gnu
	mq_sha256=434cc906dd930260aa0d727d530d02936a9236255a08cbd30b72bee50d426d54
	okfctl_sha256=020795564942e8301571be1d0da117d72885d14ed1355bfa315b7393ffd206db
	;;
*)
	echo "unsupported architecture: ${TARGETARCH}" >&2
	exit 1
	;;
esac
fetch() {
	curl -fsSL --retry 3 --retry-delay 2 --max-time 600 "$1" -o "$2"
	actual="$(sha256sum "$2" | cut -d' ' -f1)"
	if [ "${actual}" != "$3" ]; then
		echo "checksum mismatch for $1: got ${actual}, want $3" >&2
		exit 1
	fi
}
mkdir -p /tmp/dl /out/usr/local/bin
cd /tmp/dl
# mq 0.11.1, the jq-like query tool for Markdown.
fetch "https://github.com/harehare/mq/releases/download/v0.11.1/mq-${mq_target}" mq "${mq_sha256}"
install -m 0755 mq /out/usr/local/bin/mq
# okfctl 0.14.0, the OKF bundle tool. Only okfctl is extracted: the archive also
# carries okfctl-search, whose semantic index needs a model download from a
# host that is not allowlisted.
fetch "https://github.com/cwest/okfctl/releases/download/v0.14.0/okfctl_0.14.0_linux_${TARGETARCH}.tar.gz" \
	okfctl.tar.gz "${okfctl_sha256}"
tar xzf okfctl.tar.gz okfctl
install -m 0755 okfctl /out/usr/local/bin/okfctl
# Release tarballs keep the packer's uid; on an unknown base that uid may be a
# real account, so the whole tree goes to root.
chown -R 0:0 /out
FETCH

# The skills, root-owned and read-only to the agent, under a kit-specific
# prefix. The descriptor's agent-skill@1 entries name each directory, and the
# runtime exposes them in ~/.agents/skills. COPY does not reliably carry the
# git 100755 bit, so the gate scripts' modes are set explicitly.
FROM debian:trixie-slim AS assemble
COPY files/skills/ /src/skills/
RUN <<'ASSEMBLE'
set -eu
install -d -o 0 -g 0 -m 0755 /out/usr/share/md2okf-codex
cp -R /src/skills /out/usr/share/md2okf-codex/skills
find /out -type d -exec chmod 0755 {} +
find /out -type f -exec chmod 0644 {} +
chmod 0755 /out/usr/share/md2okf-codex/skills/compile-okf/scripts/check-okf.sh
chmod 0755 /out/usr/share/md2okf-codex/skills/compile-okf/scripts/init-okf.sh
chown -R 0:0 /out
install -d -o 0 -g 0 -m 0755 /out/home
install -d -o 1000 -g 1000 -m 0755 /out/home/agent /out/home/agent/.codex
ASSEMBLE

FROM scratch
COPY --from=fetch /out/ /
COPY --from=assemble /out/ /
