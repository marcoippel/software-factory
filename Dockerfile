# Dockerfile for the software-factory runner.
#
# What goes in this image (and why):
#   - python3 + pyyaml   : the orchestrator (bin/factory) is a Python script
#   - git                : the factory creates branches and commits per job
#   - gh CLI             : the GitHub adapter (adapters/platform/github.py) calls `gh`
#   - Node.js + claude   : the harness adapter (adapters/harness/claude-code.py)
#                          spawns the `claude` CLI as a subprocess
#   - .NET SDK           : the dotnet profile checks (profiles/dotnet/checks.py)
#                          run `dotnet restore/build/test/format` inside this
#                          container. Without the SDK those checks fail.
#   - plugin files       : copied into /app/plugins/software-factory/
#
# The container is meant to be run as a one-shot Job or CronJob in Kubernetes.
# Credentials are injected as env vars from a Kubernetes Secret at runtime —
# never baked into the image. Two are needed:
#   - GH_TOKEN : lets `gh` talk to GitHub (issues, branches, pull requests).
#   - Claude   : lets the `claude` CLI log in. Set ONE of these two:
#       CLAUDE_CODE_OAUTH_TOKEN  a long-lived token from your Claude
#                                subscription. Create it with
#                                `claude setup-token`. Runs use up your
#                                subscription limit.
#       ANTHROPIC_API_KEY        a pay-per-use API key. If both are set, the
#                                CLI may pick the API key, so set only one.

# ── Stage 1: download the gh CLI binary ───────────────────────────────────────
# We pull gh from the official release, so we don't depend on the apt mirror
# being up-to-date. Using a separate stage keeps the final image small.
FROM debian:bookworm-slim AS gh-downloader

ARG GH_VERSION=2.72.0

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Download the gh CLI tarball and extract just the binary.
RUN curl -fsSL \
        "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_linux_amd64.tar.gz" \
        -o /tmp/gh.tar.gz \
    && tar -xzf /tmp/gh.tar.gz -C /tmp \
    && mv "/tmp/gh_${GH_VERSION}_linux_amd64/bin/gh" /usr/local/bin/gh \
    && chmod +x /usr/local/bin/gh


# ── Stage 2: download the .NET SDK ────────────────────────────────────────────
# Debian 12 has no .NET SDK package in its normal repositories, and Microsoft
# does not publish a Debian 12 SDK image for .NET 10. So we use Microsoft's own
# install script. It downloads the portable SDK for a "channel" and unpacks it.
# As with gh, a separate stage keeps curl out of the final image.
#
# DOTNET_CHANNEL is the SDK line to install (the latest patch of that line).
# Change it when your solutions move to a newer .NET.
FROM debian:bookworm-slim AS dotnet-downloader

ARG DOTNET_CHANNEL=10.0

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://dot.net/v1/dotnet-install.sh -o /tmp/dotnet-install.sh \
    && bash /tmp/dotnet-install.sh --channel "${DOTNET_CHANNEL}" --install-dir /usr/share/dotnet


# ── Stage 3: final image ───────────────────────────────────────────────────────
FROM debian:bookworm-slim

# Install system packages:
#   git      - for branch/commit operations in job worktrees
#   nodejs   - runtime for the `claude` npm package
#   npm      - package manager used to install claude
#   python3  - orchestrator runtime
#   pip      - to install pyyaml (the only Python dependency)
#   ca-certificates - needed for HTTPS calls by gh, npm and claude
#   libicu72, libssl3, zlib1g, libstdc++6
#                    - libraries the .NET SDK needs at runtime. We copy the SDK
#                      files in below, but not the libraries it depends on.
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        nodejs \
        npm \
        python3 \
        python3-pip \
        ca-certificates \
        libicu72 \
        libssl3 \
        zlib1g \
        libstdc++6 \
    && rm -rf /var/lib/apt/lists/*

# Copy the .NET SDK from stage 2 and put `dotnet` on the PATH with a symlink.
COPY --from=dotnet-downloader /usr/share/dotnet /usr/share/dotnet
RUN ln -s /usr/share/dotnet/dotnet /usr/bin/dotnet

# Quiet .NET down for unattended runs:
#   - no telemetry sent to Microsoft
#   - no welcome banner or "first run" setup, which would slow every job
#   - invariant globalization is NOT set, so culture-sensitive tests behave as
#     they do on a developer machine (libicu72 above makes that possible)
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1 \
    DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1

# Install pyyaml. The --break-system-packages flag is required on Debian 12+,
# which marks the system Python as "externally managed" to prevent pip from
# touching packages owned by apt.
RUN pip3 install --no-cache-dir --break-system-packages pyyaml

# Install the Claude Code CLI globally. This provides the `claude` command that
# the harness adapter (adapters/harness/claude-code.py) calls for every agent run.
RUN npm install -g @anthropic-ai/claude-code

# Copy the gh binary from the downloader stage.
COPY --from=gh-downloader /usr/local/bin/gh /usr/local/bin/gh

# Copy the plugin files into the image.
# The orchestrator looks for itself at CLAUDE_PLUGIN_ROOT or relative to bin/factory,
# so placing everything under /app/plugins/software-factory/ is enough.
COPY plugins/software-factory /app/plugins/software-factory

# Copy the webhook receiver. It runs as a separate Deployment (not the CronJob)
# and listens for GitHub webhook events to trigger factory Jobs on demand.
COPY webhook_receiver.py /app/webhook_receiver.py

# Give git a safe directory config so it doesn't refuse to run in a mounted repo.
# This is needed because the job clones target repos into /workspace at runtime.
RUN git config --global --add safe.directory '*'

# The factory creates worktrees and branches inside the target repo. It does not
# need a persistent home directory, but git and gh do need a writable one.
WORKDIR /workspace

# Default command: prepare the repo checkout, then run the factory against all
# open factory-labelled issues. The entrypoint script clones or updates the repo
# on the PVC (TARGET_REPO says which one) and then calls `factory run`. The
# CronJob and the webhook Jobs both use it, so the clone logic lives in one place.
# We call it through `sh` so the executable bit does not matter.
CMD ["sh", "/app/plugins/software-factory/bin/factory-entrypoint"]
