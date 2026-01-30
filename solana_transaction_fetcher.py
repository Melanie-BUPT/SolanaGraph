import json
import logging
import os
import pathlib
import time
from datetime import datetime
from typing import List, Dict, Optional

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv()

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Define data directory structureAdd commentMore actions
DATA_DIR = pathlib.Path("data")
SOLANA_DIR = DATA_DIR / "solana_analysis"


class SolanaTransactionFetcher:
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize the Solana transaction fetcher with Helius API

        Args:
            api_key (str, optional): Helius API key. If not provided, will try to get from environment
        """
        self.api_key = api_key or os.getenv("HELIUS_API_KEY")
        if not self.api_key:
            raise ValueError("HELIUS_API_KEY not found. Please set it in your .env file or pass it directly.")

        self.base_url = f"https://api.helius.xyz/v0"
        self.transactions = []
        self.wallet_activity = {}
        self.token_transfers = []

        for directory in [DATA_DIR, SOLANA_DIR]:
            directory.mkdir(parents=True, exist_ok=True)

    def get_token_transactions(self,
                               token_mint: str,
                               limit: int = 100,
                               before: Optional[str] = None) -> List[Dict]:
        """
        Fetch transactions for a specific token mint address

        Args:
            token_mint (str): The token mint address to search for
            limit (int): Maximum number of transactions to fetch per request (max 1000)
            before (str, optional): Transaction signature to paginate from

        Returns:
            List[Dict]: List of transaction data
        """
        url = f"{self.base_url}/addresses/{token_mint}/transactions"

        params = {
            "api-key": self.api_key,
            "limit": min(limit, 100)  # Helius max is 100
        }

        if before:
            params["before"] = before

        try:
            logger.info(f"Fetching transactions for token mint: {token_mint}")
            response = requests.get(url, params=params)
            response.raise_for_status()

            data = response.json()
            logger.info(f"Retrieved {len(data)} transactions")
            return data

        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching transactions: {e}")
            return []

    def get_parsed_transactions(self,
                                token_mint: str,
                                limit: int = 100,
                                before: Optional[str] = None) -> List[Dict]:
        """
        Fetch parsed transactions with enhanced data for a specific token

        Args:
            token_mint (str): The token mint address to search for
            limit (int): Maximum number of transactions to fetch per request
            before (str, optional): Transaction signature to paginate from

        Returns:
            List[Dict]: List of parsed transaction data
        """
        url = f"{self.base_url}/addresses/{token_mint}/transactions"

        params = {
            "api-key": self.api_key,
            "limit": min(limit, 100),  # Helius max is 100
            "type": "SWAP"  # Focus on swap transactions for trading analysis
        }

        if before:
            params["before"] = before

        try:
            response = requests.get(url, params=params)
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching parsed transactions: {e}")
            return []

    def fetch_all_transactions(self,
                               token_mint: str,
                               max_transactions: int = 10000,
                               include_swaps_only: bool = True) -> List[Dict]:
        """
        Fetch all available transactions for a token with pagination

        Args:
            token_mint (str): The token mint address to search for
            max_transactions (int): Maximum total transactions to fetch
            include_swaps_only (bool): Whether to focus only on swap transactions

        Returns:
            List[Dict]: Complete list of transactions
        """
        all_transactions = []
        before_signature = None

        # Batch size for pagination. 100 is the max allowed by the API
        batch_size = 100

        logger.info(f"Starting to fetch transactions for token: {token_mint}")
        logger.info(f"Target: {max_transactions} transactions, Swaps only: {include_swaps_only}")

        while len(all_transactions) < max_transactions:
            remaining = max_transactions - len(all_transactions)
            current_limit = min(batch_size, remaining)

            if include_swaps_only:
                batch = self.get_parsed_transactions(token_mint, current_limit, before_signature)
            else:
                batch = self.get_token_transactions(token_mint, current_limit, before_signature)

            if not batch:
                logger.info("No more transactions found")
                break

            all_transactions.extend(batch)

            # Get the last transaction signature for pagination
            if batch:
                before_signature = batch[-1].get('signature')

            logger.info(f"Fetched {len(all_transactions)} total transactions so far...")

            # Rate limiting - be respectful to the API
            time.sleep(0.1)

        self.transactions = all_transactions
        logger.info(f"Completed fetching {len(all_transactions)} transactions")
        return all_transactions

    def parse_token_transfers(self, transactions: Optional[List[Dict]] = None) -> List[Dict]:
        """
        Parse token transfer information from transactions

        Args:
            transactions (List[Dict], optional): List of transactions to parse. Uses self.transactions if not provided

        Returns:
            List[Dict]: Parsed token transfer data
        """
        if transactions is None:
            transactions = self.transactions

        transfers = []

        for tx in transactions:
            try:
                signature = tx.get('signature', '')
                timestamp = tx.get('timestamp', 0)

                # Parse token transfers from the transaction
                token_transfers = tx.get('tokenTransfers', [])

                for transfer in token_transfers:
                    transfer_data = {
                        'signature': signature,
                        'timestamp': timestamp,
                        'datetime': datetime.fromtimestamp(timestamp) if timestamp else None,
                        'mint': transfer.get('mint', ''),
                        'from_address': transfer.get('fromUserAccount', ''),
                        'to_address': transfer.get('toUserAccount', ''),
                        'amount': transfer.get('tokenAmount', 0),
                        'program_id': transfer.get('fromTokenAccount', ''),
                    }

                    transfers.append(transfer_data)

            except Exception as e:
                logger.error(f"Error parsing transaction {tx.get('signature', 'unknown')}: {e}")
                continue

        self.token_transfers = transfers
        logger.info(f"Parsed {len(transfers)} token transfers")
        return transfers

    def analyze_wallet_activity(self, token_mint: str, transfers: Optional[List[Dict]] = None) -> Dict:
        """
        Analyze wallet buying and selling activity

        Args:
            token_mint (str): The specific token mint to analyze
            transfers (List[Dict], optional): Token transfers to analyze. Uses self.token_transfers if not provided

        Returns:
            Dict: Wallet activity analysis
        """
        if transfers is None:
            transfers = self.token_transfers

        wallet_stats = {}

        # Filter transfers for the specific token
        token_transfers = [t for t in transfers if t['mint'] == token_mint]

        for transfer in token_transfers:
            from_wallet = transfer['from_address']
            to_wallet = transfer['to_address']
            amount = transfer['amount']

            # Initialize wallet stats if not exists
            for wallet in [from_wallet, to_wallet]:
                if wallet and wallet not in wallet_stats:
                    wallet_stats[wallet] = {
                        'total_bought': 0,
                        'total_sold': 0,
                        'buy_transactions': 0,
                        'sell_transactions': 0,
                        'net_position': 0,
                        'first_transaction': None,
                        'last_transaction': None
                    }

            # Update stats
            if from_wallet and amount > 0:
                wallet_stats[from_wallet]['total_sold'] += amount
                wallet_stats[from_wallet]['sell_transactions'] += 1
                wallet_stats[from_wallet]['net_position'] -= amount

            if to_wallet and amount > 0:
                wallet_stats[to_wallet]['total_bought'] += amount
                wallet_stats[to_wallet]['buy_transactions'] += 1
                wallet_stats[to_wallet]['net_position'] += amount

            # Update transaction timestamps
            tx_time = transfer['datetime']
            for wallet in [from_wallet, to_wallet]:
                if wallet and tx_time:
                    if not wallet_stats[wallet]['first_transaction'] or tx_time < wallet_stats[wallet][
                        'first_transaction']:
                        wallet_stats[wallet]['first_transaction'] = tx_time
                    if not wallet_stats[wallet]['last_transaction'] or tx_time > wallet_stats[wallet][
                        'last_transaction']:
                        wallet_stats[wallet]['last_transaction'] = tx_time

        self.wallet_activity = wallet_stats
        logger.info(f"Analyzed activity for {len(wallet_stats)} unique wallets")
        return wallet_stats

    def get_top_traders(self, metric: str = 'total_volume', n: int = 20) -> List[Dict]:
        """
        Get top traders by specified metric

        Args:
            metric (str): Metric to sort by ('total_volume', 'total_bought', 'total_sold', 'net_position', 'transaction_count')
            n (int): Number of top traders to return

        Returns:
            List[Dict]: Top traders data
        """
        if not self.wallet_activity:
            logger.warning("No wallet activity data available. Run analyze_wallet_activity first.")
            return []

        traders = []
        for wallet, stats in self.wallet_activity.items():
            trader_data = {
                'wallet': wallet,
                'total_volume': stats['total_bought'] + stats['total_sold'],
                'total_bought': stats['total_bought'],
                'total_sold': stats['total_sold'],
                'net_position': stats['net_position'],
                'transaction_count': stats['buy_transactions'] + stats['sell_transactions'],
                'buy_transactions': stats['buy_transactions'],
                'sell_transactions': stats['sell_transactions'],
                'first_transaction': stats['first_transaction'],
                'last_transaction': stats['last_transaction']
            }
            traders.append(trader_data)

        # Sort by specified metric
        if metric in traders[0]:
            traders.sort(key=lambda x: x[metric], reverse=True)

        return traders[:n]

    def save_data(self, token_mint: str):
        """
        Save all collected data to files

        Args:
            token_mint (str): Token mint address for filename
            filename_prefix (str): Prefix for output files
        """
        mint_short = token_mint[:8] + "..." + token_mint[-8:] if len(token_mint) > 20 else token_mint
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        curr_dir = SOLANA_DIR / mint_short / timestamp
        curr_dir.mkdir(parents=True, exist_ok=True)

        # Save raw transactions
        if self.transactions:
            tx_file = curr_dir / f"{timestamp}_transactions.json"
            with open(tx_file, 'w') as f:
                json.dump(self.transactions, f, indent=2, default=str)
            logger.info(f"Saved {len(self.transactions)} transactions to {tx_file}")

        # Save token transfers
        if self.token_transfers:
            transfers_file = curr_dir / f"{timestamp}_transfers.csv"
            df_transfers = pd.DataFrame(self.token_transfers)
            df_transfers.to_csv(transfers_file, index=False)
            logger.info(f"Saved {len(self.token_transfers)} token transfers to {transfers_file}")

        # Save wallet activity analysis
        if self.wallet_activity:
            wallet_file = curr_dir / f"{timestamp}_wallet_activity.csv"
            wallet_data = []
            for wallet, stats in self.wallet_activity.items():
                wallet_data.append({
                    'wallet': wallet,
                    **stats
                })
            df_wallets = pd.DataFrame(wallet_data)
            df_wallets.to_csv(wallet_file, index=False)
            logger.info(f"Saved wallet activity for {len(self.wallet_activity)} wallets to {wallet_file}")

        # Save top traders summary
        top_traders = self.get_top_traders(n=50)
        if top_traders:
            traders_file = curr_dir / f"{timestamp}_top_traders.csv"
            df_traders = pd.DataFrame(top_traders)
            df_traders.to_csv(traders_file, index=False)
            logger.info(f"Saved top 50 traders to {traders_file}")

    def print_summary(self, token_mint: str):
        """
        Print a summary of the analysis

        Args:
            token_mint (str): Token mint address being analyzed
        """
        print("\n" + "=" * 80)
        print("SOLANA TOKEN TRANSACTION ANALYSIS SUMMARY")
        print("=" * 80)
        print(f"Token Mint: {token_mint}")
        print(f"Total Transactions: {len(self.transactions)}")
        print(f"Total Token Transfers: {len(self.token_transfers)}")
        print(f"Unique Wallets: {len(self.wallet_activity)}")

        if self.token_transfers:
            total_volume = sum(t['amount'] for t in self.token_transfers if t['mint'] == token_mint)
            print(f"Total Volume Transferred: {total_volume:,.2f}")

        if self.wallet_activity:
            print("\nTop 10 Traders by Volume:")
            top_traders = self.get_top_traders('total_volume', 10)
            for i, trader in enumerate(top_traders, 1):
                print(f"{i:2d}. {trader['wallet'][:8]}...{trader['wallet'][-8:]} - "
                      f"Volume: {trader['total_volume']:,.2f}, "
                      f"Net: {trader['net_position']:+,.2f}, "
                      f"Txs: {trader['transaction_count']}")


def main():
    """
    Main function to run the Solana token analysis
    """
    # Configuration
    TOKEN_MINT = input("Enter the token mint address: ").strip()

    if not TOKEN_MINT:
        logger.error("Token mint address is required")
        return

    try:
        # Initialize fetcher
        fetcher = SolanaTransactionFetcher()

        # Fetch transactions
        logger.info("Starting transaction fetch...")
        transactions = fetcher.fetch_all_transactions(
            token_mint=TOKEN_MINT,
            max_transactions=150,  # Adjust based on your needs
            include_swaps_only=True
        )

        if not transactions:
            logger.error("No transactions found for the specified token")
            return

        # Parse token transfers
        logger.info("Parsing token transfers...")
        transfers = fetcher.parse_token_transfers()

        # Analyze wallet activity
        logger.info("Analyzing wallet activity...")
        wallet_activity = fetcher.analyze_wallet_activity(TOKEN_MINT)

        # Print summary
        fetcher.print_summary(TOKEN_MINT)

        # Save all data
        logger.info("Saving data to files...")
        fetcher.save_data(TOKEN_MINT)

        logger.info("Analysis completed successfully!")

    except Exception as e:
        logger.error(f"Analysis failed: {e}")
        raise


if __name__ == "__main__":
    main()
