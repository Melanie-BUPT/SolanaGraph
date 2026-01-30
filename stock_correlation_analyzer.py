# analyzer.py
import logging
import os
from datetime import datetime, timedelta
import time
from itertools import combinations
import re

import polygon
import json
import hashlib
import pathlib
import numpy as np

import pandas as pd
import requests
from dotenv import load_dotenv

load_dotenv()

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# For GPU detection and acceleration
try:
    import cupy as cp

    HAS_GPU = True
    logger.info("CuPy detected - GPU acceleration available")
except ImportError:
    HAS_GPU = False
    logger.info("CuPy not available - using CPU only")

# Define data directory structure
DATA_DIR = pathlib.Path("data")
CACHE_DIR = DATA_DIR / "cache" / "polygon"
RESULTS_DIR = DATA_DIR / "results"
CORRELATIONS_DIR = RESULTS_DIR / "correlations"
SUMMARY_DIR = RESULTS_DIR / "summaries"


class StockCorrelationAnalyzer:
    def __init__(self, api_key=None, is_free_plan=True, test_mode=False):
        """
        Initialize the analyzer with Polygon API key

        Args:
            api_key (str): Your Polygon.io API key (not required in test_mode)
            is_free_plan (bool): Whether using Polygon's free plan (rate limits)
            test_mode (bool): If True, use cached data without API calls
        """
        self.price_data = {}
        self.correlations = {}
        self.is_free_plan = is_free_plan
        self.api_call_count = 0
        self.test_mode = test_mode

        if not test_mode and api_key:
            self.polygon_client = polygon.RESTClient(api_key=api_key, trace=False)
        elif test_mode:
            logger.info("Running in test mode - using cached data only")
            self.polygon_client = None
        else:
            logger.warning("No API key provided and not in test mode")
            self.polygon_client = None

        # Create directories if they don't exist
        for directory in [DATA_DIR, CACHE_DIR, RESULTS_DIR, CORRELATIONS_DIR, SUMMARY_DIR]:
            directory.mkdir(parents=True, exist_ok=True)

    def manage_rate_limit(self):
        """
        Manage rate limits by introducing a delay between API calls
        """
        if not self.is_free_plan or self.test_mode:
            return

        self.api_call_count += 1

        if self.api_call_count >= 5:
            logger.info("Rate limit reached. Sleeping for 65 seconds...")
            time.sleep(65)
            self.api_call_count = 0

    def _kwargs_to_filename(self, prefix="", suffix="", extension=".csv", max_length=200, hash_length=8, **kwargs):
        """
        Convert keyword arguments (ints/strings) into human-readable filenames for caching.
        Only uses hashing as a fallback when the filename would be too long.

        Args:
            prefix (str): Prefix to add to the filename
            suffix (str): Suffix to add before the extension
            extension (str): File extension (with or without dot)
            max_length (int): Maximum filename length - use hash if exceeded
            hash_length (int): Length of hash when fallback is needed
            **kwargs: Parameters to encode (should be ints, strings, or simple types)

        Returns:
            str: Human-readable filename, or hashed version if too long

        Examples:
            _kwargs_to_filename("polygon", ticker="AAPL", days=30)
            'polygon_ticker-AAPL_days-30.json'

            _kwargs_to_filename("cache", ticker="AAPL", start="2023-01-01", end="2023-12-31")
            'cache_ticker-AAPL_start-2023-01-01_end-2023-12-31.json'

            If too long, automatically falls back to hash
            _kwargs_to_filename("data", very_long_parameter_name="very_long_value"*10)
            'data_a1b2c3d4.json'
        """

        def _clean_filename_part(text):
            """Clean a string to be safe for filenames while keeping it readable."""
            # Replace common unsafe characters with safe alternatives
            text = str(text)
            text = text.replace('/', '-').replace('\\', '-').replace(':', '-')
            text = text.replace('*', '_').replace('?', '_').replace('"', "'")
            text = text.replace('<', '(').replace('>', ')').replace('|', '_')

            # Remove any remaining problematic characters but keep alphanumeric, hyphens, underscores
            text = re.sub(r'[^\w\-_.]', '_', text)

            # Clean up multiple consecutive separators
            text = re.sub(r'[_-]+', lambda m: m.group(0)[0], text)

            return text.strip('_-')

        # Ensure extension starts with dot
        if extension and not extension.startswith('.'):
            extension = '.' + extension

        # Build parameter string in human-readable format
        param_parts = []
        for key, value in sorted(kwargs.items()):  # Sort for consistency
            clean_key = _clean_filename_part(str(key))
            clean_value = _clean_filename_part(str(value))
            param_parts.append(f"{clean_key}-{clean_value}")

        # Combine all parts
        filename_parts = []
        if prefix:
            filename_parts.append(_clean_filename_part(prefix))
        if param_parts:
            filename_parts.extend(param_parts)
        if suffix:
            filename_parts.append(_clean_filename_part(suffix))

        # Create the readable filename
        readable_filename = "_".join(filename_parts) + extension

        # Check if filename is too long
        if len(readable_filename) <= max_length:
            return readable_filename

        # Fallback: create hash-based filename
        params_str = json.dumps(kwargs, sort_keys=True)
        params_hash = hashlib.md5(params_str.encode('utf-8')).hexdigest()[:hash_length]

        # Build hash-based filename
        hash_parts = []
        if prefix:
            hash_parts.append(_clean_filename_part(prefix))
        hash_parts.append(params_hash)
        if suffix:
            hash_parts.append(_clean_filename_part(suffix))

        return "_".join(hash_parts) + extension

    def _get_cache_path(self, endpoint, params):
        """
        Generate a cache file path based on the endpoint and parameters

        Args:
            endpoint (str): API endpoint name
            params (dict): API parameters

        Returns:
            pathlib.Path: Path to the cache file
        """
        dir_name = DATA_DIR / "cache" / "polygon" / endpoint
        dir_name.mkdir(parents=True, exist_ok=True)

        filename = self._kwargs_to_filename(params)

        return dir_name / filename

    def _cache_response(self, endpoint, params, data):
        """
        Cache API response to a local file

        Args:
            endpoint (str): API endpoint name
            params (dict): API parameters
            data (list | dataframe): API response data
        """
        cache_path = self._get_cache_path(endpoint, params)

        if isinstance(data, pd.DataFrame):
            data.to_csv(cache_path)
        else:
            with open(cache_path, 'w') as f:
                json.dump(data, f)

        logger.debug(f"Cached response to {cache_path}")

    def _get_cached_response(self, endpoint, params):
        """
        Get cached API response if available

        Args:
            endpoint (str): API endpoint name
            params (dict): API parameters

        Returns:
            list or None: Cached data if available, None otherwise
        """
        cache_path = self._get_cache_path(endpoint, params)

        if cache_path.exists():
            logger.debug(f"Using cached response from {cache_path}")
            if endpoint == "list_aggs":
                # Read CSV file
                df = pd.read_csv(cache_path)
                return df.to_dict(orient='records')
            else:
                with open(cache_path, 'r') as f:
                    return json.load(f)

        return None

    def get_stock_tickers(self, limit=None):
        """
        Fetch available stock tickers

        Args:
            limit (int): Number of tickers to fetch

        Returns:
            list: List of ticker symbols
        """
        endpoint = "list_tickers"
        params = {"market": "stocks", "limit": limit}

        # Check cache first
        cached_data = self._get_cached_response(endpoint, params)
        if cached_data is not None:
            logger.info(f"Using cached ticker data with {len(cached_data)} tickers")
            return cached_data

        if self.test_mode:
            logger.warning("Cannot fetch new tickers in test mode")
            return []

        try:
            all_stock_ticker_symbols = []
            tickers_generator = self.polygon_client.list_tickers(market="stocks")
            self.manage_rate_limit()

            for idx, item in enumerate(tickers_generator):
                if limit and len(all_stock_ticker_symbols) >= limit:
                    break

                if idx % 100 == 0:
                    print(f"Retrieved {idx} stock ticker symbols.")
                all_stock_ticker_symbols.append(item.ticker)

            logger.info(f"Done! Fetched {len(all_stock_ticker_symbols)} tickers")

            # Cache the results
            self._cache_response(endpoint, params, all_stock_ticker_symbols)

            return all_stock_ticker_symbols

        except requests.exceptions.RequestException as e:
            logger.error(f"Error fetching tickers: {e}")
            return []

    def get_stock_prices(self, ticker, start_date, end_date, timespan="day", multiplier=1):
        """
        Fetch historical stock prices for a ticker

        Args:
            ticker (str): Stock ticker symbol
            start_date (str): Start date in YYYY-MM-DD format
            end_date (str): End date in YYYY-MM-DD format
            timespan (str): Time span (day, week, month, etc.)
            multiplier (int): Multiplier for timespan

        Returns:
            pd.DataFrame: DataFrame with price data
        """
        endpoint = "list_aggs"
        params = {
            "ticker": ticker,
            "multiplier": multiplier,
            "timespan": timespan,
            "from": start_date,
            "to": end_date
        }

        # Check cache first
        cached_data = self._get_cached_response(endpoint, params)

        if cached_data is not None:
            aggregates = cached_data
            logger.info(f"Using cached price data for {ticker}")

            # Convert to DataFrame
            df = pd.DataFrame(aggregates)
        elif self.test_mode:
            logger.warning(f"No cached data available for {ticker} in test mode")
            return pd.DataFrame()
        else:
            # Fetch from API
            aggregates_list = []
            for a in self.polygon_client.list_aggs(ticker=ticker, multiplier=multiplier,
                                                   timespan=timespan, from_=start_date, to=end_date):
                aggregates_list.append(a.__dict__)
            self.manage_rate_limit()

            # Convert to DataFrame
            df = pd.DataFrame(aggregates_list)

            # Cache the results
            self._cache_response(endpoint, params, df)

        # Convert timestamp to datetime
        if "timestamp" not in df.columns:
            logger.error(f"Timestamp column not found in data for {ticker}")
            return pd.DataFrame()

        df['date'] = pd.to_datetime(df['timestamp'], unit='ms')

        # Calculate daily returns
        df['return'] = df['close'].pct_change()

        logger.info(f"Processed {len(df)} data points for {ticker}")
        return df[['date', 'close', 'return']].set_index('date')

    def fetch_all_price_data(self, tickers, start_date, end_date):
        """
        Fetch price data for all tickers

        Args:
            tickers (list): List of ticker symbols
            start_date (str): Start date in YYYY-MM-DD format
            end_date (str): End date in YYYY-MM-DD format
        """
        logger.info(f"Fetching price data for {len(tickers)} tickers...")

        for i, ticker in enumerate(tickers):
            logger.info(f"Processing {ticker} ({i + 1}/{len(tickers)})")

            df = self.get_stock_prices(ticker, start_date, end_date)
            if not df.empty:
                self.price_data[ticker] = df

            # Progress update
            if (i + 1) % 10 == 0:
                logger.info(f"Processed {i + 1}/{len(tickers)} tickers")

    def _calculate_correlation_gpu(self, returns1, returns2):
        """
        Calculate Pearson correlation using GPU acceleration with CuPy

        Args:
            returns1 (pd.Series): First return series
            returns2 (pd.Series): Second return series

        Returns:
            float: Correlation coefficient
        """
        try:
            # Convert to CuPy arrays
            gpu_returns1 = cp.asarray(returns1.values)
            gpu_returns2 = cp.asarray(returns2.values)

            # Remove NaN values
            mask = ~(cp.isnan(gpu_returns1) | cp.isnan(gpu_returns2))
            gpu_returns1 = gpu_returns1[mask]
            gpu_returns2 = gpu_returns2[mask]

            if len(gpu_returns1) < 2:
                return np.nan

            # Calculate correlation using CuPy
            correlation_matrix = cp.corrcoef(gpu_returns1, gpu_returns2)
            correlation = float(correlation_matrix[0, 1])

            return correlation

        except Exception as e:
            logger.debug(f"GPU correlation failed, falling back to CPU: {e}")
            # Fallback to pandas correlation
            return returns1.corr(returns2)

    def calculate_correlations(self, method='pearson', min_periods=20):
        """
        Calculate correlations between all stock pairs

        Args:
            method (str): Correlation method ('pearson', 'spearman', 'kendall')
            min_periods (int): Minimum number of overlapping periods required
        """
        logger.info("Calculating correlations between stock pairs...")

        # Get all tickers with valid data
        valid_tickers = list(self.price_data.keys())

        if len(valid_tickers) < 2:
            logger.warning("Need at least 2 tickers with valid data for correlation analysis")
            return

        # Generate all possible pairs
        pairs = list(combinations(valid_tickers, 2))
        logger.info(f"Analyzing {len(pairs)} stock pairs")

        correlation_results = []

        # Check if GPU is available and method is Pearson (GPU acceleration only for Pearson)
        use_gpu = HAS_GPU and method == 'pearson'
        if use_gpu:
            logger.info("Using GPU acceleration for correlation calculations (Pearson only)")
        else:
            if method != 'pearson':
                logger.info(f"Using CPU for {method} correlation calculations")
            else:
                logger.info("No GPU detected - using CPU for correlation calculations")

        for i, (ticker1, ticker2) in enumerate(pairs):
            try:
                # Get return data for both stocks
                returns1 = self.price_data[ticker1]['return']
                returns2 = self.price_data[ticker2]['return']

                # Align the data by date
                combined_data = pd.concat([returns1, returns2], axis=1, keys=[ticker1, ticker2])
                combined_data = combined_data.dropna()

                if len(combined_data) >= min_periods:
                    # Calculate correlation
                    if use_gpu and method == 'pearson':
                        correlation = self._calculate_correlation_gpu(
                            combined_data[ticker1],
                            combined_data[ticker2]
                        )
                    else:
                        # Use pandas for non-Pearson correlations or when GPU not available
                        correlation = combined_data[ticker1].corr(combined_data[ticker2], method=method)

                    # Store results
                    correlation_results.append({
                        'ticker1': ticker1,
                        'ticker2': ticker2,
                        'correlation': correlation,
                        'observations': len(combined_data),
                        'start_date': combined_data.index.min(),
                        'end_date': combined_data.index.max()
                    })

            except Exception as e:
                logger.error(f"Error calculating correlation for {ticker1}-{ticker2}: {e}")

            # Progress update
            if (i + 1) % 100 == 0:
                logger.info(f"Processed {i + 1}/{len(pairs)} pairs")

        # Convert to DataFrame and sort by correlation
        self.correlations = pd.DataFrame(correlation_results)
        self.correlations = self.correlations.sort_values('correlation', ascending=False)

        logger.info(f"Calculated correlations for {len(self.correlations)} pairs")

    def get_top_correlations(self, n=10, ascending=False):
        """
        Get top N correlations

        Args:
            n (int): Number of top correlations to return
            ascending (bool): If True, return lowest correlations

        Returns:
            pd.DataFrame: Top correlations
        """
        if self.correlations.empty:
            logger.warning("No correlations calculated yet")
            return pd.DataFrame()

        return self.correlations.sort_values('correlation', ascending=ascending).head(n)

    def save_results(self):
        """
        Save correlation results to files

        Args:
            results_subdirectory_name (str): Subdirectory name for results
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Save correlations
        if not self.correlations.empty:
            #subdirectory_path = CORRELATIONS_DIR
            correlation_file = CORRELATIONS_DIR / f"{timestamp}.csv"
            self.correlations.to_csv(correlation_file, index=False)
            logger.info(f"Saved correlations to {correlation_file}")

        # Save price data summary
        price_summary = []
        for ticker, df in self.price_data.items():
            price_summary.append({
                'ticker': ticker,
                'start_date': df.index.min(),
                'end_date': df.index.max(),
                'data_points': len(df),
                'avg_return': df['return'].mean(),
                'volatility': df['return'].std()
            })

        if price_summary:
            #subdirectory_path = RESULTS_DIR / results_subdirectory_name / "summary"
            summary_file = SUMMARY_DIR / f"{timestamp}.csv"
            pd.DataFrame(price_summary).to_csv(summary_file, index=False)
            logger.info(f"Saved price data summary to {summary_file}")

    def print_summary(self):
        """Print a summary of the analysis"""
        print("\n" + "=" * 60)
        print("STOCK CORRELATION ANALYSIS SUMMARY")
        print("=" * 60)

        print(f"Total stocks analyzed: {len(self.price_data)}")
        print(f"Total correlations calculated: {len(self.correlations)}")
        print(f"GPU acceleration: {'Enabled (CuPy)' if HAS_GPU else 'Disabled'}")

        if not self.correlations.empty:
            print(f"\nCorrelation Statistics:")
            print(f"  Mean correlation: {self.correlations['correlation'].mean():.4f}")
            print(f"  Std correlation: {self.correlations['correlation'].std():.4f}")
            print(f"  Min correlation: {self.correlations['correlation'].min():.4f}")
            print(f"  Max correlation: {self.correlations['correlation'].max():.4f}")

            print("\nTop 5 Highest Correlations:")
            print(self.get_top_correlations(5).to_string(index=False))

            print("\nTop 5 Lowest Correlations:")
            print(self.get_top_correlations(5, ascending=True).to_string(index=False))


def main():
    """
    Main function to run the analysis.

    To configure this script, set the following environment variables:
    - POLYGON_API_KEY: Your Polygon.io API key
    - POLYGON_FREE_PLAN: Set to "true" if using the free plan (default is "true")
    - TEST_MODE: Set to "true" to run in test mode (default is "false")
    """
    # Configuration
    API_KEY = os.getenv("POLYGON_API_KEY")
    POLYGON_FREE_PLAN = os.getenv("POLYGON_FREE_PLAN", "true").lower() == "true"
    TEST_MODE = os.getenv("TEST_MODE", "false").lower() == "true"

    # Check if we're in test mode or have an API key
    if TEST_MODE:
        logger.info("Running in TEST MODE - using cached data only")
        analyzer = StockCorrelationAnalyzer(test_mode=True)
    elif not API_KEY:
        logger.error(
            "POLYGON_API_KEY not found in environment variables and not in test mode. Please check your .env file.")
        return
    else:
        # Initialize analyzer with API key
        analyzer = StockCorrelationAnalyzer(API_KEY, is_free_plan=POLYGON_FREE_PLAN)

    try:
        # Date range for analysis (adjust as needed)
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")  # 1 year of data

        # Get list of stock tickers (adjust limit based on your API plan)
        tickers = analyzer.get_stock_tickers(limit=200)

        if not tickers:
            logger.error("No tickers found. Check your API key, connection, or test data.")
            return

        # Fetch price data for all tickers
        analyzer.fetch_all_price_data(tickers, start_date, end_date)

        # Calculate correlations
        analyzer.calculate_correlations()

        # Print summary
        analyzer.print_summary()

        # Save results
        analyzer.save_results()

    except Exception as e:
        logger.error(f"Analysis failed: {e}")
        raise e


if __name__ == "__main__":
    main()