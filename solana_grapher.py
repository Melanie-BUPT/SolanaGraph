import argparse
import os
import logging
from datetime import datetime, timedelta
import pandas as pd
import altair as alt
import requests
from dotenv import load_dotenv

load_dotenv()

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class SolanaGrapher:
    def __init__(self, api_key):
        self.api_key = api_key
        self.base_url = "https://api.polygon.io"

    def fetch_data(self, ticker, start_date, end_date, multiplier=1, timespan='day'):
        """
        Fetch historical data from Polygon.io using REST API directly
        """
        logger.info(f"Fetching data for {ticker} from {start_date} to {end_date}")
        
        url = f"{self.base_url}/v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{start_date}/{end_date}"
        params = {
            "adjusted": "true",
            "sort": "asc",
            "limit": 50000,
            "apiKey": self.api_key
        }
        
        try:
            response = requests.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.error(f"Error fetching data: {e}")
            return pd.DataFrame()
            
        if "results" not in data:
            logger.warning(f"No results found in response: {data.get('status', 'Unknown status')}")
            return pd.DataFrame()
            
        aggregates_list = data["results"]
        
        if not aggregates_list:
            logger.warning("No data fetched.")
            return pd.DataFrame()
            
        df = pd.DataFrame(aggregates_list)
        
        # Map Polygon short keys to readable names
        column_map = {
            't': 'timestamp',
            'c': 'close',
            'o': 'open',
            'h': 'high',
            'l': 'low',
            'v': 'volume',
            'vw': 'vwap',
            'n': 'transactions'
        }
        df = df.rename(columns=column_map)
        
        if 'timestamp' in df.columns:
            df['date'] = pd.to_datetime(df['timestamp'], unit='ms')
            df = df.set_index('date').sort_index()
        return df

    def add_sma(self, df, window):
        """
        Add Simple Moving Average to the DataFrame
        """
        df[f'SMA_{window}'] = df['close'].rolling(window=window).mean()
        return df

    def plot(self, df, smas, output_file='solana_price_graph.png'):
        """
        Plot price and SMAs using Vega-Altair and save to file
        """
        if df.empty:
            logger.error("No data to plot")
            return

        # Reset index to use date column
        data = df.reset_index()

        # Base chart
        base = alt.Chart(data).encode(x=alt.X('date:T', title='Date'))

        # Price line
        line = base.mark_line(color='blue').encode(
            y=alt.Y('close:Q', title='Price (USD)'),
            tooltip=['date', 'close']
        ).properties(
            title='Solana Price History'
        )

        charts = [line]
        # Colors for different SMAs
        colors = ['orange', 'green', 'red', 'purple', 'brown']
        
        for i, window in enumerate(smas):
            col_name = f'SMA_{window}'
            if col_name in df.columns:
                sma_line = base.mark_line(color=colors[i % len(colors)]).encode(
                    y=f'{col_name}:Q',
                    tooltip=['date', f'{col_name}:Q']
                )
                charts.append(sma_line)

        # Layer charts
        final_chart = alt.layer(*charts).interactive()
        
        logger.info(f"Saving chart to {output_file}")
        try:
            final_chart.save(output_file)
            logger.info("Chart saved successfully.")
        except Exception as e:
            logger.error(f"Error saving chart: {e}")
            logger.info("Ensure vl-convert-python is installed.")

def main():
    parser = argparse.ArgumentParser(description='Fetch and plot Solana price history with SMAs.')
    parser.add_argument('--ticker', type=str, default='X:SOLUSD', help='Polygon ticker symbol (default: X:SOLUSD)')
    parser.add_argument('--start', type=str, help='Start date YYYY-MM-DD (default: 1 year ago)')
    parser.add_argument('--end', type=str, help='End date YYYY-MM-DD (default: today)')
    parser.add_argument('--smas', type=int, nargs='*', help='List of SMA windows (up to 3)', default=[])
    
    args = parser.parse_args()

    api_key = os.getenv("POLYGON_API_KEY")
    if not api_key:
        logger.error("POLYGON_API_KEY not found in environment variables. Please check your .env file.")
        return

    if args.smas and len(args.smas) > 3:
        logger.error("Maximum 3 SMA windows allowed.")
        return

    end_date = args.end if args.end else datetime.now().strftime("%Y-%m-%d")
    start_date = args.start if args.start else (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")

    grapher = SolanaGrapher(api_key)
    df = grapher.fetch_data(args.ticker, start_date, end_date)
    
    if df.empty:
        return

    if args.smas:
        for window in args.smas:
            df = grapher.add_sma(df, window)

    grapher.plot(df, args.smas if args.smas else [])

if __name__ == "__main__":
    main()
