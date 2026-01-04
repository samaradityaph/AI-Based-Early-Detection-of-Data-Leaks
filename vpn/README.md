# Free VPN Setup

This project uses **Gluetun** - a lightweight VPN container that supports multiple free VPN providers.

## Quick Setup (ProtonVPN Free - Recommended)

ProtonVPN offers a **completely free tier** with unlimited bandwidth.

### Step 1: Create Free Account

1. Go to [protonvpn.com/free](https://protonvpn.com/free)
2. Sign up for a **free account**
3. Verify your email

### Step 2: Get OpenVPN Credentials

1. Log in to [account.protonvpn.com](https://account.protonvpn.com)
2. Go to **Account** → **OpenVPN / IKEv2 username**
3. Copy your **OpenVPN username** and **password** (different from login!)

### Step 3: Update docker-compose.yml

Edit `docker-compose.yml` and update these lines:

```yaml
- OPENVPN_USER=your_protonvpn_username      # Paste your OpenVPN username
- OPENVPN_PASSWORD=your_protonvpn_password  # Paste your OpenVPN password
```

### Step 4: Run

```bash
docker-compose up --build
```

---

## Alternative: Windscribe Free

Windscribe offers **10GB/month free** with email signup.

### Setup

1. Sign up at [windscribe.com](https://windscribe.com)
2. Confirm email to get 10GB/month
3. Update `docker-compose.yml`:

```yaml
# Comment out ProtonVPN lines and uncomment Windscribe:
- VPN_SERVICE_PROVIDER=windscribe
- OPENVPN_USER=your_windscribe_username
- OPENVPN_PASSWORD=your_windscribe_password
- SERVER_CITIES=Toronto
```

---

## Free Server Locations

### ProtonVPN Free
| Country | Speed |
|---------|-------|
| Netherlands | Fast |
| Japan | Medium |
| USA | Medium |

### Windscribe Free
| Country | Data Limit |
|---------|------------|
| 10+ countries | 10GB/month |

---

## Verify VPN is Working

After starting, check the VPN IP:

```bash
docker exec darkweb-vpn wget -qO- http://ipinfo.io
```

This should show the VPN server's IP and location, not your real IP.

---

## Troubleshooting

### VPN Not Connecting

1. Check credentials are correct (OpenVPN credentials, not login!)
2. Try a different server country
3. Check logs: `docker logs darkweb-vpn`

### ProtonVPN Free Servers Full

Free servers can get crowded. Try:
- Different time of day
- Different country (Netherlands, Japan, USA)

### Windscribe Data Limit

If you hit the 10GB limit, either:
- Wait for monthly reset
- Switch to ProtonVPN Free (unlimited)
