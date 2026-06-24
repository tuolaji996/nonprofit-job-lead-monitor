# Running With systemd

This example runs the monitor every 2 hours with a small randomized delay.

## 1. Install

```bash
sudo mkdir -p /opt/nonprofit-job-lead-monitor
sudo chown -R "$USER":"$USER" /opt/nonprofit-job-lead-monitor
git clone https://github.com/tuolaji996/nonprofit-job-lead-monitor.git /opt/nonprofit-job-lead-monitor/app
cd /opt/nonprofit-job-lead-monitor/app
python3 -m pip install -e .
cp config.example.json /opt/nonprofit-job-lead-monitor/config.json
nonprofit-job-lead-monitor --config /opt/nonprofit-job-lead-monitor/config.json --baseline
```

## 2. Install Unit Files

Copy the templates:

```bash
sudo cp systemd/nonprofit-job-lead-monitor.service /etc/systemd/system/
sudo cp systemd/nonprofit-job-lead-monitor.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now nonprofit-job-lead-monitor.timer
```

## 3. Check Status

```bash
systemctl list-timers --all | grep nonprofit-job-lead-monitor
systemctl status nonprofit-job-lead-monitor.timer
journalctl -u nonprofit-job-lead-monitor.service -n 80 --no-pager
cat /opt/nonprofit-job-lead-monitor/reports/latest.md
```

## 4. Change The Schedule

Edit:

```bash
sudo systemctl edit --full nonprofit-job-lead-monitor.timer
```

Then reload:

```bash
sudo systemctl daemon-reload
sudo systemctl restart nonprofit-job-lead-monitor.timer
```
