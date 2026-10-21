# Trovex — Product Requirements Document (PRD)

## 1. Product Overview
**Product Name:** Trovex

**Product Description:**  
Trovex is a web-based trading practice platform where users can view market data, explore forex, cryptocurrency, and stock markets, and practise placing trades.

## 2. Product Goals
- Provide a simple, modern trading dashboard.
- Allow users to create accounts and log in securely.
- Display market prices and charts.
- Allow users to practise trading with virtual funds.
- Track practice balances, positions, and order history.

## 3. Target Users
People who want to learn about financial markets and practise trading.

## 4. Core Features
- User registration and login.
- Password visibility toggle.
- Authenticated dashboard.
- Forex, crypto, and stock market tabs.
- Market quotes and charts.
- Virtual practice account.
- Buy and sell practice orders.
- Account balance and positions.
- Order history.
- Logout functionality.

## 5. User Journey
1. User visits the website.
2. User creates an account.
3. User logs in.
4. User enters the dashboard.
5. User selects a market.
6. User views prices and charts.
7. User places a practice order.
8. User reviews their virtual balance, positions, and orders.

## 6. Technology Stack
- Frontend: HTML, CSS, JavaScript.
- Backend: Python and FastAPI.
- Data storage: JSON files for the current prototype.
- Market data and trading integration: Existing market-data services and Alpaca paper trading.

## 7. Security Requirements
- Hash passwords before storing them.
- Validate login tokens on protected endpoints.
- Keep each user's practice account and order history separate.
- Protect API credentials.
- Use HTTPS and secure session handling before public deployment.

## 8. Current Limitations
- Authentication requires further testing.
- Practice accounts must be separated by user.
- JSON storage is suitable only for a prototype.
- Real-money trading is not implemented as a production-ready service.

## 9. Success Criteria
- Users can register and log in successfully.
- Only authenticated users can access their account data.
- Market data and charts load correctly.
- Practice orders update virtual balances and positions.
- Different users have separate practice accounts.
- The website works on desktop and mobile devices.

## 10. Future Improvements
- Database integration.
- Improved charts and technical indicators.
- Responsive mobile design.
- Better error messages and account recovery.
- Additional market-data sources.
