import os
import io
import logging
from datetime import datetime, timedelta
from dotenv import load_dotenv
import yfinance as yf
import pandas as pd
import pandas_ta as ta
import mplfinance as mpf
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from telegram.constants import ChatAction, ParseMode

from ai_client import AIClient, ChatHistory, PROVIDER_PRESETS
from image_client import ImageClient

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
MODE = os.getenv("MODE", "polling")

# AI module
ai = AIClient()
chat_history = ChatHistory(max_turns=20)
# Image module (gratis via Pollinations.ai, no API key)
img_client = ImageClient()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def to_yf_symbol(symbol: str) -> str:
    """Normalisasi simbol ke format Yahoo Finance (gratis)."""
    s = symbol.upper().strip()
    crypto_map = {
        "BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD",
        "BNB": "BNB-USD", "XRP": "XRP-USD", "ADA": "ADA-USD",
        "DOGE": "DOGE-USD", "MATIC": "MATIC-USD", "DOT": "DOT-USD",
    }
    forex_map = {
        "EURUSD": "EURUSD=X", "GBPUSD": "GBPUSD=X", "USDJPY": "USDJPY=X",
        "AUDUSD": "AUDUSD=X", "USDCAD": "USDCAD=X", "XAUUSD": "GC=F",
        "XAGUSD": "SI=F",
    }
    if s in crypto_map:
        return crypto_map[s]
    if s in forex_map:
        return forex_map[s]
    if s.endswith("-USD") or "=X" in s or "=F" in s:
        return s
    return s


def detect_market(symbol: str) -> str:
    s = symbol.upper()
    if any(c in s for c in ["USD", "BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE"]):
        if "-USD" in s or s in ["BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "MATIC", "DOT"]:
            return "crypto"
        if "=X" in s or s.endswith("USD"):
            return "forex"
    return "stock"


def looks_like_symbol(text: str) -> bool:
    """
    True hanya kalau teks PASTI terlihat seperti simbol ticker/forex.
    Default-routing aman: kalau ragu, treat sebagai chat (AI).
    """
    t = text.strip()
    if not t or " " in t or len(t) > 12:
        return False
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-=.")
    if not all(c in allowed for c in t.upper()):
        return False
    upper = t.upper()
    # Pola ticker eksplisit: mengandung =, -USD, .JK, .KL, dll
    if any(p in upper for p in ["=X", "=F", "-USD", ".JK", ".KL", ".HK", ".TO"]):
        return True
    # Crypto: BTC, ETH, dll → selalu kapital & dari whitelist
    crypto_set = {"BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "MATIC", "DOT", "AVAX", "LINK", "TON"}
    if upper in crypto_set:
        return True
    # Forex 6 char uppercase (EURUSD, GBPUSD, XAUUSD, USDJPY, dll)
    if len(upper) == 6 and upper.isalpha() and upper.isupper():
        return True
    # Saham US: 1-5 char ALL CAPS (AAPL, MSFT, TSLA, NVDA, F, dll)
    if t.isupper() and t.isalpha() and 1 <= len(t) <= 5:
        return True
    return False


async def fetch_data(symbol: str, period: str = "3mo", interval: str = "1d"):
    """Ambil data dari Yahoo Finance (gratis, no API key)."""
    yf_sym = to_yf_symbol(symbol)
    ticker = yf.Ticker(yf_sym)
    df = ticker.history(period=period, interval=interval, auto_adjust=True)
    if df.empty:
        raise ValueError(f"Tidak ada data untuk {symbol} ({yf_sym})")
    return df, yf_sym


def calculate_indicators(df: pd.DataFrame) -> dict:
    """Hitung indikator teknikal populer (gratis via pandas-ta)."""
    ind = {}
    close = df["Close"]

    ind["rsi14"] = float(ta.rsi(close, length=14).iloc[-1])
    macd = ta.macd(close, fast=12, slow=26, signal=9)
    ind["macd"] = float(macd["MACD_12_26_9"].iloc[-1])
    ind["macd_signal"] = float(macd["MACDs_12_26_9"].iloc[-1])
    ind["macd_hist"] = float(macd["MACDh_12_26_9"].iloc[-1])

    ind["sma20"] = float(ta.sma(close, length=20).iloc[-1])
    ind["sma50"] = float(ta.sma(close, length=50).iloc[-1])
    ind["sma200"] = float(ta.sma(close, length=200).iloc[-1]) if len(df) >= 200 else None

    bb = ta.bbands(close, length=20, std=2)
    ind["bb_upper"] = float(bb["BBU_20_2.0"].iloc[-1])
    ind["bb_middle"] = float(bb["BBM_20_2.0"].iloc[-1])
    ind["bb_lower"] = float(bb["BBL_20_2.0"].iloc[-1])

    stoch = ta.stoch(df["High"], df["Low"], close)
    ind["stoch_k"] = float(stoch["STOCHk_14_3_3"].iloc[-1])
    ind["stoch_d"] = float(stoch["STOCHd_14_3_3"].iloc[-1])

    ind["atr14"] = float(ta.atr(df["High"], df["Low"], close, length=14).iloc[-1])
    ind["adx14"] = float(ta.adx(df["High"], df["Low"], close, length=14)["ADX_14"].iloc[-1])

    return ind


def make_recommendation(df: pd.DataFrame, ind: dict) -> tuple[str, int, list[str]]:
    """
    Sinyal sederhana: jumlah score dari beberapa indikator.
    Return: (label, score, reasons)
    score: -10 s/d +10, positif = bullish
    """
    score = 0
    reasons = []

    rsi = ind["rsi14"]
    if rsi < 30:
        score += 2; reasons.append(f"RSI {rsi:.1f} oversold (bullish)")
    elif rsi > 70:
        score -= 2; reasons.append(f"RSI {rsi:.1f} overbought (bearish)")
    else:
        reasons.append(f"RSI {rsi:.1f} netral")

    if ind["macd_hist"] > 0:
        score += 1; reasons.append("MACD histogram positif (bullish)")
    else:
        score -= 1; reasons.append("MACD histogram negatif (bearish)")

    close = float(df["Close"].iloc[-1])
    if close > ind["sma20"] > ind["sma50"]:
        score += 2; reasons.append("Harga > SMA20 > SMA50 (uptrend)")
    elif close < ind["sma20"] < ind["sma50"]:
        score -= 2; reasons.append("Harga < SMA20 < SMA50 (downtrend)")
    else:
        reasons.append("MA campur (netral)")

    if ind["sma200"] is not None:
        if close > ind["sma200"]:
            score += 1; reasons.append("Di atas SMA200 (bullish jangka panjang)")
        else:
            score -= 1; reasons.append("Di bawah SMA200 (bearish jangka panjang)")

    if close > ind["bb_upper"]:
        score -= 1; reasons.append("Harga tembus BB upper (jenuh beli)")
    elif close < ind["bb_lower"]:
        score += 1; reasons.append("Harga tembus BB lower (jenuh jual)")

    if ind["stoch_k"] < 20 and ind["stoch_k"] > ind["stoch_d"]:
        score += 1; reasons.append("Stochastic oversold & cross naik")
    elif ind["stoch_k"] > 80 and ind["stoch_k"] < ind["stoch_d"]:
        score -= 1; reasons.append("Stochastic overbought & cross turun")

    if ind["adx14"] > 25:
        reasons.append(f"ADX {ind['adx14']:.0f} (tren kuat)")

    if score >= 4:
        label = "STRONG BUY"
    elif score >= 2:
        label = "BUY"
    elif score <= -4:
        label = "STRONG SELL"
    elif score <= -2:
        label = "SELL"
    else:
        label = "HOLD / NETRAL"
    return label, score, reasons


def format_analysis(symbol: str, df: pd.DataFrame, ind: dict, label: str, score: int, reasons: list[str]) -> str:
    close = float(df["Close"].iloc[-1])
    prev = float(df["Close"].iloc[-2])
    change = close - prev
    change_pct = (change / prev) * 100
    market = detect_market(symbol)
    arrow = "🟢" if change >= 0 else "🔴"

    lines = [
        f"📊 *Analisa {symbol.upper()}* ({market})",
        f"{arrow} *Harga*: {close:,.4f}",
        f"   Change: {change:+,.4f} ({change_pct:+.2f}%)",
        "",
        "📈 *Indikator:*",
        f"  • RSI(14):  {ind['rsi14']:.2f}",
        f"  • MACD:     {ind['macd']:.4f} (signal {ind['macd_signal']:.4f})",
        f"  • Stoch:    K={ind['stoch_k']:.1f}  D={ind['stoch_d']:.1f}",
        f"  • SMA20:    {ind['sma20']:,.4f}",
        f"  • SMA50:    {ind['sma50']:,.4f}",
    ]
    if ind.get("sma200"):
        lines.append(f"  • SMA200:   {ind['sma200']:,.4f}")
    lines += [
        f"  • BB:       {ind['bb_lower']:,.4f} / {ind['bb_middle']:,.4f} / {ind['bb_upper']:,.4f}",
        f"  • ATR(14):  {ind['atr14']:,.4f}",
        f"  • ADX(14):  {ind['adx14']:.1f}",
        "",
        f"🎯 *Sinyal*: *{label}* (skor: {score:+d})",
        "",
        "📝 *Alasan*:",
    ]
    for r in reasons:
        lines.append(f"  - {r}")
    lines += [
        "",
        f"⏰ {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "⚠️ Bukan saran finansial. DYOR.",
    ]
    return "\n".join(lines)


def make_chart(df: pd.DataFrame, symbol: str) -> bytes:
    """Render candlestick chart + MA20/MA50 + BB ke PNG (gratis via mplfinance)."""
    df = df.tail(60).copy()
    df.index = pd.to_datetime(df.index).tz_localize(None)

    close = df["Close"]
    sma20 = ta.sma(close, length=20)
    sma50 = ta.sma(close, length=50)
    bb = ta.bbands(close, length=20, std=2)

    add_plots = [
        mpf.make_addplot(sma20, color="orange", width=1.0, label="SMA20"),
        mpf.make_addplot(sma50, color="blue", width=1.0, label="SMA50"),
    ]
    if bb is not None:
        add_plots += [
            mpf.make_addplot(bb["BBU_20_2.0"], color="gray", width=0.7, linestyle="--"),
            mpf.make_addplot(bb["BBL_20_2.0"], color="gray", width=0.7, linestyle="--"),
        ]

    buf = io.BytesIO()
    mc = mpf.make_marketcolors(up="g", down="r", edge="inherit", wick="inherit", volume="inherit")
    style = mpf.make_mpf_style(marketcolors=mc, gridstyle="--", y_on_right=True)
    mpf.plot(
        df, type="candle", style=style, addplot=add_plots,
        title=f"\n{symbol.upper()} - 60 candles",
        ylabel="Price", volume=True, tight_layout=True,
        savefig=dict(fname=buf, dpi=110, bbox_inches="tight"),
    )
    buf.seek(0)
    return buf.getvalue()


# ===== Handlers =====
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    ai_status = "✅ aktif" if ai.config.is_configured() else "❌ belum diset (butuh API key)"
    await update.message.reply_text(
        "🤖 *Bot Analisa + AI Trading*\n\n"
        "📊 *Analisa (gratis, via Yahoo Finance)*\n"
        "• `/analyze BTC` - sinyal + indikator\n"
        "• `/chart ETH` - chart PNG\n"
        "• `/info AAPL` - info instrumen\n"
        "• `/symbols` - daftar simbol populer\n\n"
        f"🧠 *AI Chat*: {ai_status}\n"
        f"   Provider: `{ai.config.provider}`\n"
        f"   Model: `{ai.config.model}`\n"
        "• `/ai <pertanyaan>` - tanya AI\n"
        "• `/provider` - ganti provider/model\n"
        "• `/reset` - hapus riwayat chat\n\n"
        "🎨 *Generate Gambar* (gratis, via Pollinations)\n"
        "• `/img kucing oren lucu`\n"
        "• Atau ketik: `buatkan gambar sunset di Bali`\n\n"
        "Cara pakai cepat:\n"
        "1. Ketik `BTC` → analisa otomatis\n"
        "2. Ketik `apa itu RSI?` → tanya AI\n"
        "3. Ketik `buatkan gambar kucing` → AI gambar\n\n"
        "⚠️ Bukan saran finansial. DYOR.",
        parse_mode="Markdown",
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "📖 *Bantuan*\n\n"
        "*Perintah Analisa:*\n"
        "• `/analyze <SIMBOL>` - indikator + sinyal\n"
        "• `/chart <SIMBOL>` - chart candlestick\n"
        "• `/info <SIMBOL>` - info dasar\n"
        "• `/symbols` - daftar simbol\n\n"
        "*Perintah AI:*\n"
        "• `/ai <pertanyaan>` - tanya AI\n"
        "• `/provider [nama]` - lihat/ganti provider\n"
        "• `/model [nama]` - lihat/ganti model\n"
        "• `/reset` - hapus riwayat percakapan\n\n"
        "*Generate Gambar:*\n"
        "• `/img <prompt>` - generate gambar dari teks\n"
        "  Contoh: `/img kucing oren lucu, high quality`\n\n"
        "💡 *Tips*: ketik simbol saja (mis. `ETH`, `XAUUSD`) untuk analisa cepat. "
        "Kalimat panjang akan diarahkan ke AI. "
        "Untuk gambar, mulai dengan `buatkan gambar ...` atau pakai `/img`.",
        parse_mode="Markdown",
    )


async def symbols_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "📋 *Simbol Populer:*\n\n"
        "*Crypto:*\nBTC, ETH, SOL, BNB, XRP, ADA, DOGE, MATIC, DOT\n\n"
        "*Saham US:*\nAAPL, MSFT, GOOGL, AMZN, TSLA, NVDA, META, NFLX\n\n"
        "*Forex:*\nEURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD\n\n"
        "*Komoditas:*\nXAUUSD (Gold), XAGUSD (Silver)\n\n"
        "Atau simbol Yahoo Finance lengkap: `GC=F`, `BTC-USD`, dll",
        parse_mode="Markdown",
    )


async def analyze_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Format: /analyze <SIMBOL>\nContoh: /analyze BTC")
        return
    symbol = context.args[0]
    msg = await update.message.reply_text(f"⏳ Mengambil data {symbol.upper()}...")

    try:
        df, yf_sym = await fetch_data(symbol, period="3mo", interval="1d")
        ind = calculate_indicators(df)
        label, score, reasons = make_recommendation(df, ind)
        text = format_analysis(symbol, df, ind, label, score, reasons)
        await msg.edit_text(text, parse_mode="Markdown")
    except Exception as e:
        logger.exception("analyze error")
        await msg.edit_text(f"❌ Gagal analisa {symbol}: {e}")


async def chart_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Format: /chart <SIMBOL>\nContoh: /chart BTC")
        return
    symbol = context.args[0]
    msg = await update.message.reply_text(f"⏳ Render chart {symbol.upper()}...")

    try:
        df, yf_sym = await fetch_data(symbol, period="3mo", interval="1d")
        png = make_chart(df, symbol)
        await msg.delete()
        await update.message.reply_photo(
            photo=png,
            caption=f"📈 Chart {symbol.upper()} (60 candle terakhir) - via Yahoo Finance",
        )
    except Exception as e:
        logger.exception("chart error")
        await msg.edit_text(f"❌ Gagal render chart {symbol}: {e}")


async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Format: /info <SIMBOL>")
        return
    symbol = context.args[0].upper()
    try:
        yf_sym = to_yf_symbol(symbol)
        info = yf.Ticker(yf_sym).info or {}
        name = info.get("longName") or info.get("shortName") or symbol
        text = (
            f"ℹ️ *{name}*\n"
            f"Symbol: `{yf_sym}`\n"
            f"Market: {info.get('market', '?')}\n"
            f"Currency: {info.get('currency', '?')}\n"
            f"Exchange: {info.get('exchange', '?')}\n"
        )
        await update.message.reply_text(text, parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ Gagal ambil info {symbol}: {e}")


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Auto: kalau pesan terlihat seperti simbol → analisa, selain itu → tanya AI."""
    text = update.message.text.strip()
    if not text or text.startswith("/"):
        return
    if extract_image_prompt(text):
        await image_handler(update, context, extract_image_prompt(text))
        return
    if looks_like_symbol(text):
        context.args = [text]
        await analyze_cmd(update, context)
    else:
        await ai_chat_handler(update, context, text)


# Trigger keywords (Indonesia + English) untuk auto-detect image request
IMAGE_TRIGGERS = (
    "buatkan gambar", "buatkan gambar", "buat gambar", "generate gambar",
    "tolong buatkan gambar", "tolong buat gambar", "coba buatkan gambar",
    "gambar ", "tampilkan gambar", "render gambar",
    "generate image", "create image", "make image", "draw ", "render ",
)


def extract_image_prompt(text: str) -> str:
    """Kalau text terdeteksi sebagai image request, return prompt-nya. Else None."""
    low = text.lower().strip()
    # Harus cukup panjang supaya "gambar" sebagai kata benda biasa tidak ke-trigger
    if len(low) < 8:
        return None
    for trig in IMAGE_TRIGGERS:
        if low.startswith(trig) or f" {trig}" in low[:60]:
            prompt = text
            for t in IMAGE_TRIGGERS:
                idx = prompt.lower().find(t)
                if idx != -1:
                    prompt = prompt[idx + len(t):].lstrip(" :,.?!")
                    break
            if prompt and len(prompt) >= 3:
                return prompt
    return None


async def image_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, prompt: str):
    """Generate gambar & kirim sebagai foto Telegram."""
    chat_id = update.effective_chat.id
    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.UPLOAD_PHOTO)
    msg = await update.message.reply_text(f"🎨 Generate gambar: *{prompt[:80]}*...\n⏳ 10-30 detik...", parse_mode="Markdown")

    try:
        png_bytes = await img_client.generate(prompt)
        await msg.delete()
        await update.message.reply_photo(
            photo=png_bytes,
            caption=f"🎨 {prompt}\n\nModel: Pollinations (flux) • gratis",
        )
    except Exception as e:
        logger.exception("image error")
        await msg.edit_text(f"❌ Gagal generate gambar: {e}")


async def img_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Perintah eksplisit /img <prompt>."""
    if not context.args:
        await update.message.reply_text(
            "Format: `/img <prompt>`\n"
            "Contoh:\n"
            "• `/img kucing oren lucu`\n"
            "• `/img sunset di Bali, cinematic`\n"
            "• `/img logo cyberpunk, neon`",
            parse_mode="Markdown",
        )
        return
    prompt = " ".join(context.args)
    await image_handler(update, context, prompt)


async def ai_chat_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    """Handler AI chat - support /ai command & auto-routing dari teks panjang."""
    user_id = update.effective_user.id
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    history = chat_history.get(user_id)
    try:
        reply = await ai.chat(text, history=history)
    except Exception as e:
        logger.exception("ai chat error")
        reply = f"❌ Error: {e}"

    chat_history.append(user_id, "user", text)
    chat_history.append(user_id, "assistant", reply)

    # Pecah kalau terlalu panjang (Telegram limit 4096)
    for i in range(0, len(reply), 4000):
        await update.message.reply_text(reply[i:i + 4000], parse_mode=ParseMode.MARKDOWN)


async def ai_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Perintah eksplisit /ai <pertanyaan>."""
    if not context.args:
        await update.message.reply_text(
            "Format: `/ai <pertanyaan>`\nContoh: `/ai jelaskan RSI dalam 50 kata`",
            parse_mode="Markdown",
        )
        return
    text = " ".join(context.args)
    await ai_chat_handler(update, context, text)


async def provider_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Lihat/ganti AI provider."""
    if context.args:
        new = context.args[0].lower().strip()
        if new not in PROVIDER_PRESETS:
            names = ", ".join(PROVIDER_PRESETS.keys())
            await update.message.reply_text(f"❌ Provider tidak dikenal. Pilihan: {names}")
            return
        ai.config.provider = new
        preset = PROVIDER_PRESETS[new]
        ai.config.base_url = preset["base_url"]
        if preset["free_models"]:
            ai.config.model = preset["free_models"][0]
        # tutup client lama biar recreate dengan base_url baru
        await ai.close()
        await update.message.reply_text(
            f"✅ Provider diganti ke *{new}*\n"
            f"Base URL: `{ai.config.base_url}`\n"
            f"Model default: `{ai.config.model}`\n\n"
            f"Set `AI_API_KEY` di `.env` lalu restart, atau pakai `/model` untuk set model tertentu.",
            parse_mode="Markdown",
        )
        return

    lines = ["🧠 *AI Provider Konfigurasi*\n"]
    lines.append(f"Aktif: *{ai.config.provider}* | Model: `{ai.config.model}`")
    lines.append(f"Base URL: `{ai.config.base_url or '-'}`")
    lines.append(f"API Key: {'✅ ada' if ai.config.api_key else '❌ belum diset'}")
    lines.append("\n*Provider yang didukung:*\n")
    for name, info in PROVIDER_PRESETS.items():
        free = ", ".join(info["free_models"][:3]) if info["free_models"] else "tidak ada"
        lines.append(f"• `{name}` - free: {free}")
    lines.append("\nCara pakai:\n`/provider openrouter` lalu set `AI_API_KEY` di `.env`")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def model_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Lihat/ganti model pada provider aktif."""
    preset = PROVIDER_PRESETS.get(ai.config.provider, {})
    free = preset.get("free_models", [])

    if context.args:
        ai.config.model = context.args[0].strip()
        await update.message.reply_text(
            f"✅ Model diganti ke `{ai.config.model}`\nPakai `/ai halo` untuk test.",
            parse_mode="Markdown",
        )
        return

    lines = [
        f"🧠 Model aktif: *{ai.config.model}*",
        f"Provider: *{ai.config.provider}*\n",
    ]
    if free:
        lines.append("*Model gratis yang disarankan:*")
        for m in free:
            mark = " ← aktif" if m == ai.config.model else ""
            lines.append(f"• `{m}`{mark}")
        lines.append("\nGanti: `/model <nama_model>`")
    else:
        lines.append("Provider ini tidak punya preset model gratis. Set manual: `/model <nama>`")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def reset_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Hapus riwayat percakapan user."""
    user_id = update.effective_user.id
    chat_history.clear(user_id)
    await update.message.reply_text("🗑️ Riwayat chat dihapus. Mulai percakapan baru.")


def main() -> None:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN belum diset")

    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("symbols", symbols_cmd))
    app.add_handler(CommandHandler("analyze", analyze_cmd))
    app.add_handler(CommandHandler("chart", chart_cmd))
    app.add_handler(CommandHandler("info", info_cmd))
    app.add_handler(CommandHandler("ai", ai_cmd))
    app.add_handler(CommandHandler("img", img_cmd))
    app.add_handler(CommandHandler("provider", provider_cmd))
    app.add_handler(CommandHandler("model", model_cmd))
    app.add_handler(CommandHandler("reset", reset_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    if MODE == "webhook":
        if not WEBHOOK_URL:
            raise RuntimeError("WEBHOOK_URL wajib di-set untuk mode webhook")
        logger.info("Menjalankan bot WEBHOOK di %s", WEBHOOK_URL)
        app.run_webhook(
            listen="0.0.0.0", port=PORT,
            url_path=TOKEN, webhook_url=f"{WEBHOOK_URL}/{TOKEN}",
        )
    else:
        logger.info("Menjalankan bot POLLING (lokal)")
        app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
