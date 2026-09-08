from decimal import Decimal
from playwright.sync_api import sync_playwright


INVESTING_URL = "https://www.investing.com/currencies/cny-rub"


def get_cny_rub_rate() -> Decimal:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/151.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
            locale="en-US",
        )

        try:
            page.goto(
                INVESTING_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            price_element = page.locator(
                '[data-test="instrument-header-details"] '
                '[data-test="instrument-price-last"]'
            )

            price_element.wait_for(
                state="visible",
                timeout=30000,
            )

            price_text = price_element.inner_text().strip()

            return Decimal(price_text)

        finally:
            browser.close()

rate = get_cny_rub_rate()
print("CNY/RUB:", rate)
print("Тип:", type(rate))