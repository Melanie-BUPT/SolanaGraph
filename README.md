
**TRADING ANALYSIS TOOL**

This is a collection of Python scripts that's intended to do basic trading analysis, namely finding the correlations
of the movements of different pairs of stocks and fetching Solana transaction data.  

---

Here's an outline of how it works for the stock analysis part:

-it uses the Polygon.io API to fetch a number of stock ticker symbols

-it then fetches the aggregates (price data timeseries) for each stock

-it then calculates the correlation of the price movements of each pair of stocks

-it then saves both the correlation results and some summary statistics to a CSV file

-it then outputs some of the highest and lowest correlation pairs to the console

---

Here's how to set it up:

1. Stock analysis requires a Polygon.io API key. You can get one by signing up for the "Stocks Basic" plan at
   https://polygon.io/pricing.
   
   (It's free, but the rate limit is pretty strict at 5 requests per minute.
   The code handles rate limiting by tracking the number of requests made and sleeping for 65 seconds when
   the limit is reached.  It's possible to have the code execute quickly by using a subset of ticker pairs.)

2. This code is tested with Python 3.12.  There shouldn't be any major compatibility issues, but I recommend
   grabbing a 3.12 interpreter download and spinning up a venv if there are any doubts.
   (https://docs.python.org/3/library/venv.html)

3. At the project directory (at the same level as analyzer.py) run the following command to install requirements:
   pip install -r requirements.txt

4. Create a ".env" file in the project directory (at the same level as analyzer.py).  Format it as shown at the bottom.

5. Run stock_correlation_analyzer.py

6. That's it!

---


Here's how to set up the Solana data fetcher:

1. Solana data retrieval requires a Helius API key. You can get one for free at:
   https://www.helius.dev/pricing.

2. This code is tested with Python 3.12.  There shouldn't be any major compatibility issues, but I recommend
   grabbing a 3.12 interpreter download and spinning up a venv if there are any doubts.
   (https://docs.python.org/3/library/venv.html)

3. In your venv, at the project directory (at the same level as solana_transaction_fetcher.py) run the following command to install requirements:
   pip install -r requirements.txt

4. Create a ".env" file in the project directory (at the same level as analyzer.py).  Format it as shown at the bottom.

5. Run solana_transaction_fetcher.py

6. When it requests a token mint address, here's one that at time of writing works: tdzUKGeAchLRzpYBzmBWEGaoP7E8EQ8hPv8Eqi8pump .  (Please note we have no affiliation with this token.  Other mint addresses can be found online if preferred.)

7. That's it!


---

.env file format:

POLYGON_API_KEY=[insert yours here]

POLYGON_FREE_PLAN=true

HELIUS_API_KEY=[insert yours here]