#!/bin/bash
# Run on Oracle Always Free Ubuntu ARM VM (2 OCPU/12GB) after signup.
set -e
sudo apt-get update && sudo apt-get install -y docker.io git
sudo systemctl enable --now docker
git clone https://github.com/GhostedAdmin/clipit.git ~/clipit || (cd ~/clipit && git pull)
cd ~/clipit/full
sudo docker build -t clipit .
sudo docker rm -f clipit 2>/dev/null || true
sudo docker run -d --name clipit --restart unless-stopped -p 80:7860 -e PORT=7860 clipit
echo "ClipiT full live at http://$(curl -s ifconfig.me)/  (open port 80 in OCI security list + VM firewall)"
