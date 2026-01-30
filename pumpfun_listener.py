import asyncio
import os

import requests
import websockets
import json

from dotenv import load_dotenv

load_dotenv()


class PumpFunListener:
    def __init__(self):
        self.helius_base_url = f"https://api.helius.xyz/v0"
        self.api_key = os.getenv("HELIUS_API_KEY")
        if not self.api_key:
            raise ValueError("HELIUS_API_KEY not found. Please set it in your .env file or pass it directly.")
        pass

    def test_get_asset(self):
        url = "https://mainnet.helius-rpc.com/?api-key=" + self.api_key

        #id: F9Lw3ki3hJ7PF9HQXsBzoY8GyE6sPoEZZdXJBsTTD2rk

        payload = {

            "jsonrpc": "2.0",
            "id": "1",
            "method": "getAsset",
            "params": {"id": "FHF46ULN7gnbEMD6WZ3SFwgYftQDvNF7vVNbn9zDpump"}
        }
        headers = {"Content-Type": "application/json"}

        response = requests.request("POST", url, json=payload, headers=headers)
        response_json = response.json()
        print(response_json)

        pass

    async def subscribe(self):
        # https://pumpportal.fun/data-api/real-time
        uri = "wss://pumpportal.fun/api/data"
        async with websockets.connect(uri) as websocket:
            # Subscribing to token creation events
            payload = {
                "method": "subscribeNewToken",
            }
            await websocket.send(json.dumps(payload))

            async for message in websocket:
                print(json.loads(message))

        # # Run the subscribe function
        # asyncio.get_event_loop().run_until_complete(self.subscribe())


# if __name__ == "__main__":
#
#     listener = PumpFunListener()
#
#     listener.test_get_asset()
#
#     asyncio.run(listener.subscribe())
#
#     print(33333333333333)



import requests
from datetime import datetime
import pandas as pd

HELIUS_API_KEY = "207a2ee8-3065-486f-b0ad-d3612831bdb6"
TOKEN_MINT = "FHF46ULN7gnbEMD6WZ3SFwgYftQDvNF7vVNbn9zDpump"
SOL_USD_PRICE = 140  # Update this to current SOL price

def get_token_supply(mint):
    url = f"https://api.helius.xyz/v0/token-metadata?api-key={HELIUS_API_KEY}"
    response = requests.post(url, json={"mintAccounts": [mint]})
    response.raise_for_status()
    metadata = response.json()[0]
    raw_supply = int(metadata["onChainAccountInfo"]["accountInfo"]["data"]["parsed"]["info"]["supply"])
    decimals = int(metadata["onChainAccountInfo"]["accountInfo"]["data"]["parsed"]["info"]["decimals"])
    return raw_supply / (10 ** decimals)

def get_transactions(mint, limit=1000):
    url = f"https://api.helius.xyz/v0/token-transactions?api-key={HELIUS_API_KEY}"
    params = {
        "mint": mint,
        "limit": limit,
        "type": "transfer",
        "sort": "desc"
    }
    response = requests.get(url, params=params)
    response.raise_for_status()
    return response.json()

def parse_price_points(transactions, total_supply):
    price_points = []
    grouped = {}

    for tx in transactions:
        sig = tx['signature']
        if sig not in grouped:
            grouped[sig] = []
        grouped[sig].append(tx)

    for sig, txs in grouped.items():
        token_received = 0.0
        sol_spent = 0.0
        usdc_spent = 0.0
        timestamp = None

        for tx in txs:
            mint = tx['mint']
            amount = float(tx['amount'])
            ts = tx['timestamp']
            timestamp = datetime.utcfromtimestamp(ts)

            if mint == TOKEN_MINT and tx['token_standard'] == 'Fungible':
                if tx['to_user_account'] != "":
                    token_received += amount
            elif mint == "So11111111111111111111111111111111111111112":
                sol_spent += amount
            elif mint == "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v":
                usdc_spent += amount

        if token_received > 0:
            total_spent_usd = (sol_spent * SOL_USD_PRICE) + usdc_spent
            price = total_spent_usd / token_received
            market_cap = price * total_supply
            price_points.append({
                "datetime": timestamp,
                "token_received": token_received,
                "sol_spent": sol_spent,
                "usdc_spent": usdc_spent,
                "total_spent_usd": total_spent_usd,
                "price_per_token": price,
                "market_cap": market_cap,
                "tx": sig
            })

    return price_points

def main():
    total_supply = get_token_supply(TOKEN_MINT)
    print(f"Total supply: {total_supply:,.0f} tokens")

    txs = get_transactions(TOKEN_MINT, limit=500)
    prices = parse_price_points(txs, total_supply)

    df = pd.DataFrame(prices)
    df.sort_values("datetime", inplace=True)
    pd.set_option("display.float_format", lambda x: f"{x:,.8f}")
    print(df[["datetime", "price_per_token", "market_cap", "token_received", "total_spent_usd", "tx"]])
    df.to_csv("price_history_with_market_cap.csv", index=False)

if __name__ == "__main__":
    main()

