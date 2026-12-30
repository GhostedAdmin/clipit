# ClipiT FULL hosting — free options checked Dec 30, 2026
App needs: Flask+FFmpeg+faster-whisper+OpenCV+onnxruntime, ~1.5-3GB RAM peak, long renders.

| Host | Free? | Specs | Verdict |
|---|---|---|---|
| Oracle Always Free | $0 forever, card verification (no charge unless upgrade) | 2 OCPU ARM / 12GB / 200GB / 10TB | ✅ BEST — only truly-free box that fits |
| Hugging Face Spaces | Docker/CPU now needs PRO $9/mo (changed 2026) | 2vCPU/16GB | ❌ not free anymore |
| Render free | $0 no card | 512MB/0.1CPU, sleeps 15min, ~1min wake | ⚠️ too small; whisper+ffmpeg will OOM/crawl |
| Koyeb free | new users paid-only, $29 hold | 512MB/0.1vCPU | ❌ |
| Northflank Sandbox | $20/mo resources, card required | ~0.5vCPU/1GB fits budget | ⚠️ tight RAM, card |
| Railway/Fly | trial credits only | — | ❌ not ongoing free |

## Marcel's 5-min Oracle signup (only step Dash can't do — card check is his)
1. oracle.com/cloud/free → Start for free. Pick home region US (Ashburn/Phoenix — can't change later).
2. Verify phone + card (temporary hold, removed 3-5 days, $0 unless you upgrade — do NOT upgrade).
3. Console → Compute → Instances → Create: Ubuntu 24.04, shape VM.Standard.A1.Flex, 2 OCPU / 12GB (Always Free eligible badge), add SSH key or download private key.
4. Networking → VCN → Security List → add ingress 0.0.0.0/0 TCP 80. On VM: sudo iptables -I INPUT -p tcp --dport 80 -j ACCEPT
5. SSH in, run: bash oracle-setup.sh (in repo full/). Done → http://<public-ip>/
Capacity note: A1 "out of host capacity" happens; retry / other availability domain.
Idle reclaim: Oracle may reclaim idle Always-Free VMs — real usage avoids it.
Then Dash wires clipit-editor.vercel.app landing → full editor URL + re-tests export.
