from app.broker.fake_broker import FakeBroker


def test_buy_then_sell_updates_cash_and_position():
    b = FakeBroker(cash=10000.0, slippage_bps=0.0)
    b.submit_order("TSLA", "buy", 10, price=100.0)
    assert b.get_position("TSLA").qty == 10
    assert b.get_account().cash == 9000.0

    b.mark("TSLA", 110.0)
    assert b.get_account().equity == 10100.0  # 9000 cash + 10 * 110

    b.submit_order("TSLA", "sell", 10, price=110.0)
    assert b.get_position("TSLA") is None
    assert b.get_account().cash == 10100.0


def test_slippage_applied_to_fills():
    b = FakeBroker(cash=10000.0, slippage_bps=10.0)  # 0.10%
    buy = b.submit_order("TSLA", "buy", 1, price=100.0)
    sell = b.submit_order("TSLA", "sell", 1, price=100.0)
    assert buy.price > 100.0
    assert sell.price < 100.0


def test_clock_open_flag():
    assert FakeBroker(is_open=False).get_clock().is_open is False
    assert FakeBroker(is_open=True).get_clock().is_open is True
