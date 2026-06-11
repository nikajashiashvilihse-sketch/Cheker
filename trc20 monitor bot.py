#!/usr/bin/env python3
"""
TRC-20 Wallet Monitor Bot
Monitors a TRON wallet for incoming transactions and sends Telegram notifications.

Requirements:
    pip install requests python-telegram-bot==13.15

Usage:
    1. Fill in BOT_TOKEN, CHAT_ID, and WALLET_ADDRESS below
    2. Run: python trc20_monitor_bot.py
"""

import time
import requests
import logging
from datetime import datetime

# ─── CONFIG ────────────────────────────────────────────────────────────────────
BOT_TOKEN      = "8870115742:AAFaPLr6ojKk8NytAdpmBxSmOq0neMF99zA"
CHAT_ID        = "8307119615"
WALLET_ADDRESS = "TUkHKquu2GjQbdWLrMsStTLpPNToU4UkM2"  # TRC-20 wallet to monitor
CHECK_INTERVAL = 10                        # Seconds between checks
# ───────────────────────────────────────────────────────────────────────────────

TRON_API_BASE  = "https://api.trongrid.io"
USDT_CONTRACT  = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"  # Official USDT TRC-20

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

seen_tx_ids: set = set()


def send_telegram(message: str) -> bool:
    """Send a Telegram message via Bot API."""
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        r.raise_for_status()
        return True
    except Exception as e:
        log.error(f"Telegram send failed: {e}")
        return False


def get_trx_transactions() -> list:
    """Fetch recent TRX (native) transfers to the wallet."""
    url = f"{TRON_API_BASE}/v1/accounts/{WALLET_ADDRESS}/transactions"
    params = {"limit": 20, "only_to": "true", "order_by": "block_timestamp,desc"}
    try:
        r = requests.get(url, params=params, timeout=15)
        r.raise_for_status()
        return r.json().get("data", [])
    except Exception as e:
        log.warning(f"TRX fetch error: {e}")
        return []


def get_trc20_transactions() -> list:
    """Fetch recent TRC-20 token transfers to the wallet (USDT etc.)."""
    url = f"{TRON_API_BASE}/v1/accounts/{WALLET_ADDRESS}/transactions/trc20"
    params = {"limit": 20, "order_by": "block_timestamp,desc"}
    try:
        r = requests.get(url, params=params, timeout=15)
        r.raise_for_status()
        return r.json().get("data", [])
    except Exception as e:
        log.warning(f"TRC-20 fetch error: {e}")
        return []


def format_trx_alert(tx: dict) -> str:
    """Build a readable alert message for a TRX transfer."""
    raw_amount = tx.get("raw_data", {}).get("contract", [{}])[0] \
                   .get("parameter", {}).get("value", {}).get("amount", 0)
    amount_trx = raw_amount / 1_000_000
    sender = tx.get("raw_data", {}).get("contract", [{}])[0] \
                .get("parameter", {}).get("value", {}).get("owner_address", "Unknown")
    tx_id = tx.get("txID", "")
    ts = tx.get("block_timestamp", 0)
    dt = datetime.utcfromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M:%S UTC") if ts else "Unknown"

    return (
        f"💎 <b>New TRX Received!</b>\n\n"
        f"💰 Amount: <b>{amount_trx:.6f} TRX</b>\n"
        f"📤 From: <code>{sender}</code>\n"
        f"🕐 Time: {dt}\n"
        f"🔗 <a href='https://tronscan.org/#/transaction/{tx_id}'>View on TronScan</a>"
    )


def format_trc20_alert(tx: dict) -> str:
    """Build a readable alert message for a TRC-20 token transfer."""
    token_info = tx.get("token_info", {})
    symbol     = token_info.get("symbol", "TOKEN")
    decimals   = int(token_info.get("decimals", 6))
    raw_value  = int(tx.get("value", 0))
    amount     = raw_value / (10 ** decimals)
    sender     = tx.get("from", "Unknown")
    tx_id      = tx.get("transaction_id", "")
    ts         = tx.get("block_timestamp", 0)
    dt         = datetime.utcfromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M:%S UTC") if ts else "Unknown"

    emoji = "💵" if symbol == "USDT" else "🪙"

    return (
        f"{emoji} <b>New {symbol} Received!</b>\n\n"
        f"💰 Amount: <b>{amount:,.2f} {symbol}</b>\n"
        f"📤 From: <code>{sender}</code>\n"
        f"🕐 Time: {dt}\n"
        f"🔗 <a href='https://tronscan.org/#/transaction/{tx_id}'>View on TronScan</a>"
    )


def load_initial_seen():
    """Pre-load existing tx IDs so we don't alert on old transactions at startup."""
    log.info("Loading existing transactions (will not alert on these)...")
    for tx in get_trx_transactions():
        seen_tx_ids.add(tx.get("txID", ""))
    for tx in get_trc20_transactions():
        seen_tx_ids.add(tx.get("transaction_id", ""))
    log.info(f"Loaded {len(seen_tx_ids)} existing tx IDs.")


def check_new_transactions():
    """Check for new transactions and send alerts for any unseen ones."""
    new_alerts = 0

    # Check TRX
    for tx in get_trx_transactions():
        tx_id = tx.get("txID", "")
        if tx_id and tx_id not in seen_tx_ids:
            seen_tx_ids.add(tx_id)
            msg = format_trx_alert(tx)
            if send_telegram(msg):
                log.info(f"Alert sent for TRX tx: {tx_id[:16]}...")
                new_alerts += 1

    # Check TRC-20 tokens (USDT etc.)
    for tx in get_trc20_transactions():
        tx_id = tx.get("transaction_id", "")
        to_addr = tx.get("to", "")
        # Only alert if we're the recipient
        if tx_id and tx_id not in seen_tx_ids and to_addr.lower() == WALLET_ADDRESS.lower():
            seen_tx_ids.add(tx_id)
            msg = format_trc20_alert(tx)
            symbol = tx.get("token_info", {}).get("symbol", "TOKEN")
            if send_telegram(msg):
                log.info(f"Alert sent for {symbol} tx: {tx_id[:16]}...")
                new_alerts += 1

    if new_alerts == 0:
        log.info("No new transactions.")


def main():
    log.info(f"🚀 Starting TRC-20 Monitor Bot")
    log.info(f"📍 Watching wallet: {WALLET_ADDRESS}")
    log.info(f"⏱  Check interval: {CHECK_INTERVAL}s")

    # Validate config
    if "YOUR_" in BOT_TOKEN or "YOUR_" in CHAT_ID or "YOUR_" in WALLET_ADDRESS:
        log.error("❌ Please fill in BOT_TOKEN, CHAT_ID, and WALLET_ADDRESS in the config section!")
        return

    # Load existing transactions to avoid duplicate alerts on startup
    load_initial_seen()

    # Send startup confirmation
    send_telegram(
        f"✅ <b>TRC-20 Monitor Started</b>\n\n"
        f"📍 Wallet: <code>{WALLET_ADDRESS}</code>\n"
        f"⏱ Checking every {CHECK_INTERVAL} seconds\n\n"
        f"I'll notify you of all incoming TRX and TRC-20 token transfers."
    )

    log.info("✅ Bot is running. Waiting for transactions...\n")

    while True:
        try:
            check_new_transactions()
        except Exception as e:
            log.error(f"Unexpected error: {e}")
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
