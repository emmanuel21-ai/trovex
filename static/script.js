// Password show/hide toggle — used on login.html and signup.html
document.querySelectorAll('.toggle-password').forEach(btn => {
    btn.addEventListener('click', () => {
        const input = document.getElementById(btn.dataset.target);
        const eyeIcon = btn.querySelector('.icon-eye');
        const eyeOffIcon = btn.querySelector('.icon-eye-off');
        const isHidden = input.type === 'password';
        input.type = isHidden ? 'text' : 'password';
        eyeIcon.style.display = isHidden ? 'none' : 'block';
        eyeOffIcon.style.display = isHidden ? 'block' : 'none';
        btn.setAttribute('aria-label', isHidden ? 'Hide password' : 'Show password');
    });
});

async function api(path, options = {}) {
    const headers = { ...(options.headers || {}) };
    const token = localStorage.getItem('trovex_token');

    if (token) {
        headers.Authorization = `Bearer ${token}`;
    }

    const res = await fetch(path, { ...options, headers });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || res.statusText);
    return body;
}

// Login form — only present on login.html
const loginForm = document.getElementById('loginForm');
if (loginForm) {
    loginForm.addEventListener('submit', async e => {
        e.preventDefault();
        const msg = document.getElementById('loginMessage');
        msg.className = 'form-message';

        const emailOrPhone = document.getElementById('login-email').value.trim();
        const password = document.getElementById('login-password').value;

        try {
            const result = await api('/api/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ emailOrPhone, password }),
            });
            localStorage.setItem('trovex_token', result.token);
            msg.textContent = 'Logged in successfully. Taking you to your dashboard...';
            msg.className = 'form-message show success';
            setTimeout(() => { window.location.href = 'dashboard.html'; }, 1200);
        } catch (err) {
            msg.textContent = err.message;
            msg.className = 'form-message show error';
        }
    });
}

// Signup form — only present on signup.html
const signupForm = document.getElementById('signupForm');
if (signupForm) {
    signupForm.addEventListener('submit', async e => {
        e.preventDefault();
        const msg = document.getElementById('signupMessage');
        msg.className = 'form-message';

        const name = document.getElementById('signup-name').value.trim();
        const email = document.getElementById('signup-email').value.trim();
        const phone = document.getElementById('signup-phone').value.trim();
        const password = document.getElementById('signup-password').value;

        try {
            await api('/api/signup', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, email, phone, password }),
            });
            msg.textContent = 'Account created successfully. Taking you to log in...';
            msg.className = 'form-message show success';
            setTimeout(() => { window.location.href = 'login.html'; }, 1200);
        } catch (err) {
            msg.textContent = err.message;
            msg.className = 'form-message show error';
        }
    });
}

// "Start trading" buttons — only present on index.html
document.querySelectorAll('.product-button').forEach(btn => {
    btn.addEventListener('click', () => {
        window.location.href = 'dashboard.html';
    });
});

// ==== DASHBOARD (dashboard.html only) ====
const dashTabs = document.querySelectorAll('.dash-tab');
if (dashTabs.length) {

    // Training / Real Money tabs
    dashTabs.forEach(tab => {
        tab.addEventListener('click', () => {
            document.querySelectorAll('.dash-tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.dash-panel').forEach(p => p.classList.remove('active'));
            tab.classList.add('active');
            document.getElementById('tab-' + tab.dataset.tab).classList.add('active');
        });
    });

    // ---------- state ----------
    const marketTabs = document.querySelectorAll('.market-tab');
    const MARKET_UI = {
        stocks: { qtyLabel: 'Quantity (shares)', step: 1,     min: 1,      value: 1 },
        crypto: { qtyLabel: 'Quantity (coins)',  step: 0.001, min: 0.0001, value: 0.01 },
        forex:  { qtyLabel: 'Units',             step: 1000,  min: 1,      value: 1000 },
    };
    const MAX_POINTS = 150;

    let markets = { stocks: [], crypto: [], forex: [] };
    let currentMarket = 'stocks';
    let selectedSymbol = null;
    let tradeSide = 'buy';
    let buffers = {};        // symbol -> list of recent prices (the live chart data)
    let lastShown = {};      // used to flash prices green/red when they change
    let marketToken = 0;     // changes whenever the market tab changes, so old responses get ignored
    let statusNote = '';
    let feedError = '';

    // ---------- formatting ----------
    const fmtMoney = n => '$' + (n ?? 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const fmtPrice = v => (v == null || isNaN(v)) ? '—' : (currentMarket === 'forex' ? v.toFixed(5) : fmtMoney(v));
    const fmtAxis = v => v >= 100 ? v.toFixed(2) : v >= 10 ? v.toFixed(3) : v.toFixed(5);

    // ---------- charts (plain SVG) ----------
    function buildPath(values, width, height, padding) {
        const min = Math.min(...values), max = Math.max(...values);
        const range = (max - min) || 1;
        const step = (width - padding * 2) / (values.length - 1 || 1);
        return values.map((v, i) => {
            const x = padding + i * step;
            const y = padding + (height - padding * 2) * (1 - (v - min) / range);
            return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
        }).join(' ');
    }

    function drawSparkline(svg, values) {
        if (!svg || values.length < 2) return;
        const color = values[values.length - 1] >= values[0] ? '#29D68A' : '#FF5C5C';
        svg.innerHTML = `<path d="${buildPath(values, 56, 24, 2)}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>`;
    }

    function drawMainChart(values) {
        const svg = document.getElementById('mainChart');
        const W = svg.clientWidth || 600, H = 220;
        svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
        if (values.length < 2) { svg.innerHTML = ''; return; }

        const padL = 8, padR = 64, padT = 14, padB = 14;
        let min = Math.min(...values), max = Math.max(...values);
        const spread = max - min;
        const pad = spread === 0 ? (Math.abs(max) * 0.0005 || 0.5) : spread * 0.15;
        min -= pad; max += pad;

        const x = i => padL + i * (W - padL - padR) / (values.length - 1);
        const y = v => padT + (H - padT - padB) * (1 - (v - min) / (max - min));
        const last = values[values.length - 1];
        const color = last >= values[0] ? '#29D68A' : '#FF5C5C';

        const line = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
        const area = `${line} L${x(values.length - 1).toFixed(1)},${H - padB} L${x(0).toFixed(1)},${H - padB} Z`;

        let grid = '';
        for (let k = 0; k < 4; k++) {
            const v = min + (max - min) * k / 3;
            const gy = y(v);
            grid += `<line x1="${padL}" x2="${W - padR}" y1="${gy.toFixed(1)}" y2="${gy.toFixed(1)}" stroke="rgba(255,255,255,0.06)"/>` +
                    `<text x="${W - padR + 6}" y="${(gy + 3).toFixed(1)}" fill="#93A0B4" font-size="10">${fmtAxis(v)}</text>`;
        }
        const lx = x(values.length - 1), ly = y(last);

        svg.innerHTML = `
            <defs>
                <linearGradient id="chartFade" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="${color}" stop-opacity="0.25"/>
                    <stop offset="100%" stop-color="${color}" stop-opacity="0"/>
                </linearGradient>
            </defs>
            ${grid}
            <path d="${area}" fill="url(#chartFade)" stroke="none"/>
            <path d="${line}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
            <line x1="${padL}" x2="${W - padR}" y1="${ly.toFixed(1)}" y2="${ly.toFixed(1)}" stroke="${color}" stroke-dasharray="3 3" opacity="0.5"/>
            <circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="4" fill="${color}"/>
            <rect x="${W - padR + 2}" y="${(ly - 9).toFixed(1)}" width="60" height="18" rx="4" fill="${color}"/>
            <text x="${W - padR + 7}" y="${(ly + 4).toFixed(1)}" fill="#06100c" font-size="10" font-weight="700">${fmtAxis(last)}</text>`;
    }

    // ---------- live updates ----------
    function flash(el, price, key) {
        const prev = lastShown[key];
        lastShown[key] = price;
        if (prev == null || prev === price) return;
        el.classList.remove('flash-up', 'flash-down');
        void el.offsetWidth;
        el.classList.add(price > prev ? 'flash-up' : 'flash-down');
        setTimeout(() => el.classList.remove('flash-up', 'flash-down'), 450);
    }

    function renderNote() {
        const el = document.getElementById('chartNote');
        el.textContent = feedError ? 'Live feed problem: ' + feedError : statusNote;
        el.className = 'chart-note' + (feedError ? ' error' : '');
    }

    function buildWatchlist() {
        const container = document.getElementById('watchlistRows');
        container.innerHTML = markets[currentMarket].map(sym => `
            <div class="watchlist-row" data-symbol="${sym}">
                <div class="wl-left">
                    <span class="wl-symbol">${sym}</span>
                    <svg class="wl-spark" viewBox="0 0 56 24"></svg>
                </div>
                <div class="wl-right">
                    <div class="wl-price">—</div>
                    <div class="wl-change">—</div>
                </div>
            </div>`).join('');
        container.querySelectorAll('.watchlist-row').forEach(row => {
            row.addEventListener('click', () => selectSymbol(row.dataset.symbol));
        });
    }

    function updateWatchlist() {
        document.querySelectorAll('#watchlistRows .watchlist-row').forEach(row => {
            const sym = row.dataset.symbol;
            const buf = buffers[sym] || [];
            row.classList.toggle('selected', sym === selectedSymbol);
            if (!buf.length) return;
            const last = buf[buf.length - 1], first = buf[0];
            const pct = first ? (last - first) / first * 100 : 0;
            const priceEl = row.querySelector('.wl-price');
            const changeEl = row.querySelector('.wl-change');
            priceEl.textContent = fmtPrice(last);
            changeEl.textContent = (pct >= 0 ? '+' : '') + pct.toFixed(2) + '%';
            changeEl.className = 'wl-change ' + (pct >= 0 ? 'dash-chg-up' : 'dash-chg-down');
            flash(priceEl, last, sym);
            drawSparkline(row.querySelector('.wl-spark'), buf.slice(-40));
        });
    }

    function updateMainChart() {
        document.getElementById('chartSymbol').textContent = selectedSymbol || '—';
        const buf = buffers[selectedSymbol] || [];
        if (!buf.length) return;
        drawMainChart(buf);
        const last = buf[buf.length - 1], first = buf[0];
        const pct = first ? (last - first) / first * 100 : 0;
        const priceEl = document.getElementById('chartPrice');
        priceEl.textContent = fmtPrice(last);
        flash(priceEl, last, 'main:' + selectedSymbol);
        const changeEl = document.getElementById('chartChange');
        changeEl.textContent = (pct >= 0 ? '+' : '') + pct.toFixed(2) + '%';
        changeEl.className = 'card-chart-change ' + (pct >= 0 ? 'up' : 'down');
    }

    function selectSymbol(symbol) {
        selectedSymbol = symbol;
        updateWatchlist();
        updateMainChart();
        updateTradeSummary();
    }

    // ---------- order ticket ----------
    const tradeBuyBtn = document.getElementById('tradeBuyBtn');
    const tradeSellBtn = document.getElementById('tradeSellBtn');
    const tradeQtyInput = document.getElementById('tradeQty');
    const tradeSubmitBtn = document.getElementById('tradeSubmitBtn');
    const tradeSymbolEl = document.getElementById('tradeSymbol');
    const tradeEstTotalEl = document.getElementById('tradeEstTotal');
    const tradeMessageEl = document.getElementById('tradeMessage');

    function applyTradeUi(market) {
        const ui = MARKET_UI[market];
        document.getElementById('tradeQtyLabel').textContent = ui.qtyLabel;
        tradeQtyInput.step = ui.step;
        tradeQtyInput.min = ui.min;
        tradeQtyInput.value = ui.value;
        tradeMessageEl.className = 'form-message';
    }

    function setTradeSide(side) {
        tradeSide = side;
        tradeBuyBtn.classList.toggle('active', side === 'buy');
        tradeSellBtn.classList.toggle('active', side === 'sell');
        tradeSubmitBtn.textContent = side === 'buy' ? 'Place Buy Order' : 'Place Sell Order';
        tradeSubmitBtn.classList.toggle('sell', side === 'sell');
        updateTradeSummary();
    }

    function updateTradeSummary() {
        tradeSymbolEl.textContent = selectedSymbol || '—';
        const buf = buffers[selectedSymbol] || [];
        const price = buf.length ? buf[buf.length - 1] : 0;
        const qty = parseFloat(tradeQtyInput.value) || 0;
        tradeEstTotalEl.textContent = price ? fmtMoney(price * qty) : '—';
    }

    tradeBuyBtn.addEventListener('click', () => setTradeSide('buy'));
    tradeSellBtn.addEventListener('click', () => setTradeSide('sell'));
    tradeQtyInput.addEventListener('input', updateTradeSummary);

    tradeSubmitBtn.addEventListener('click', async () => {
        const qty = parseFloat(tradeQtyInput.value);
        if (!qty || qty <= 0) {
            tradeMessageEl.textContent = 'Enter a quantity greater than zero.';
            tradeMessageEl.className = 'form-message show error';
            return;
        }
        try {
            const order = await api('/api/orders', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ symbol: selectedSymbol, qty, side: tradeSide, market: currentMarket }),
            });
            tradeMessageEl.textContent = `Order placed: ${order.side.toUpperCase()} ${order.qty} ${order.symbol} — status: ${order.status}`;
            tradeMessageEl.className = 'form-message show success';
            refreshSlow();
        } catch (err) {
            tradeMessageEl.textContent = err.message;
            tradeMessageEl.className = 'form-message show error';
        }
    });

    // ---------- polling ----------
    let ticking = false;

    async function tick() {
        if (ticking || !markets[currentMarket].length) return;
        ticking = true;
        const token = marketToken, market = currentMarket;
        try {
            const quotes = await api('/api/quotes?market=' + market);
            if (token !== marketToken) return;
            for (const [sym, price] of Object.entries(quotes)) {
                const buf = (buffers[sym] = buffers[sym] || []);
                // Forex updates only every ~30s (free data plan), so only add a point when the price really changed.
                if (market === 'forex' && buf.length && buf[buf.length - 1] === price) continue;
                buf.push(price);
                if (buf.length > MAX_POINTS) buf.shift();
            }
            feedError = '';
            renderNote();
            updateWatchlist();
            updateMainChart();
            updateTradeSummary();
        } catch (err) {
            if (token === marketToken) { feedError = err.message; renderNote(); }
        } finally {
            ticking = false;
        }
    }

    async function refreshSlow() {
        const token = marketToken, market = currentMarket;
        const [accR, posR, ordR, stR] = await Promise.allSettled([
            api('/api/account?market=' + market),
            api('/api/positions?market=' + market),
            api('/api/orders?market=' + market),
            api('/api/status?market=' + market),
        ]);
        if (token !== marketToken) return;

        if (accR.status === 'fulfilled') {
            document.getElementById('statCash').textContent = fmtMoney(accR.value.cash);
            document.getElementById('statEquity').textContent = fmtMoney(accR.value.equity);
            document.getElementById('statBP').textContent = fmtMoney(accR.value.buying_power);
        } else {
            document.getElementById('statCash').textContent = 'Error';
            console.error('Account failed:', accR.reason.message);
        }

        const pBody = document.getElementById('positionsBody');
        if (posR.status === 'fulfilled') {
            pBody.innerHTML = posR.value.length
                ? posR.value.map(p => {
                    const up = p.unrealized_pl >= 0;
                    return `<tr>
                        <td>${p.symbol}</td>
                        <td class="num">${p.qty}</td>
                        <td class="num">${fmtPrice(p.avg_entry_price)}</td>
                        <td class="num">${fmtPrice(p.current_price)}</td>
                        <td class="num ${up ? 'dash-chg-up' : 'dash-chg-down'}">${up ? '+' : ''}${fmtMoney(p.unrealized_pl)}</td>
                    </tr>`;
                }).join('')
                : '<tr><td colspan="5" class="dash-empty">No open positions yet.</td></tr>';
        } else {
            pBody.innerHTML = `<tr><td colspan="5" class="dash-empty">Error: ${posR.reason.message}</td></tr>`;
        }

        const oBody = document.getElementById('ordersBody');
        if (ordR.status === 'fulfilled') {
            oBody.innerHTML = ordR.value.length
                ? ordR.value.map(o => `
                    <tr>
                        <td>${o.symbol}</td>
                        <td class="${o.side === 'buy' ? 'dash-chg-up' : 'dash-chg-down'}">${o.side.toUpperCase()}</td>
                        <td class="num">${o.qty ?? '—'}</td>
                        <td class="num">${o.filled_avg_price ? fmtPrice(o.filled_avg_price) : '—'}</td>
                        <td>${o.status}</td>
                    </tr>`).join('')
                : '<tr><td colspan="5" class="dash-empty">No orders yet.</td></tr>';
        } else {
            oBody.innerHTML = `<tr><td colspan="5" class="dash-empty">Error: ${ordR.reason.message}</td></tr>`;
        }

        if (stR.status === 'fulfilled') {
            const s = stR.value;
            const badge = document.getElementById('statusBadge');
            badge.textContent = s.label;
            badge.className = 'status-badge ' + s.state;
            if (s.note) {
                statusNote = s.note;                       // crypto and forex explain themselves
            } else if (s.state === 'closed') {
                const when = s.next_open
                    ? ' (opens ' + new Date(s.next_open).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' }) + ' your time)'
                    : '';
                statusNote = 'The US stock market is closed, so prices are paused' + when + '. Switch to Crypto to see a market moving right now.';
            } else {
                statusNote = '';
            }
            renderNote();
        }
    }

    // ---------- switching markets ----------
    async function loadMarket(market) {
        currentMarket = market;
        marketToken++;
        const token = marketToken;
        buffers = {};
        lastShown = {};
        feedError = '';
        statusNote = '';
        selectedSymbol = markets[market][0] || null;

        marketTabs.forEach(t => t.classList.toggle('active', t.dataset.market === market));
        applyTradeUi(market);
        buildWatchlist();
        document.getElementById('chartSymbol').textContent = selectedSymbol || '—';
        document.getElementById('chartPrice').textContent = '—';
        document.getElementById('chartChange').textContent = '—';
        document.getElementById('chartChange').className = 'card-chart-change';
        document.getElementById('statusBadge').textContent = '…';
        document.getElementById('statusBadge').className = 'status-badge';
        document.getElementById('mainChart').innerHTML = '';
        renderNote();
        updateTradeSummary();

        // give every chart some recent history to start from
        await Promise.all(markets[market].map(async sym => {
            const hist = await api(`/api/history?symbol=${encodeURIComponent(sym)}&market=${market}`).catch(() => []);
            if (token !== marketToken) return;
            buffers[sym] = hist.map(b => b.c);
        }));
        if (token !== marketToken) return;

        refreshSlow();
        await tick();
    }

    marketTabs.forEach(t => t.addEventListener('click', () => {
        if (t.dataset.market !== currentMarket) loadMarket(t.dataset.market);
    }));
    window.addEventListener('resize', updateMainChart);

    (async function init() {
        try {
            markets = await api('/api/markets');
        } catch (err) {
            document.getElementById('watchlistRows').innerHTML =
                `<div class="dash-empty">Could not reach the server: ${err.message}</div>`;
            return;
        }
        await loadMarket('stocks');
        setInterval(tick, 2000);
        setInterval(refreshSlow, 10000);
    })();
}