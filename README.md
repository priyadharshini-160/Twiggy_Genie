# 🍃 Twiggy Genie – AI-Powered Food Ordering Assistant

Twiggy Genie is an AI-powered food ordering assistant that helps users discover restaurants and dishes based on their dietary preferences, allergen restrictions, location, and budget.

It provides a conversational food ordering experience using a commerce API and Model Context Protocol (MCP) tools to search restaurants, explore menus, manage carts, preview orders, and place orders.

## 🚀 Live Demo

**Live Application:** https://twiggy-genie-7jrs.onrender.com

**GitHub Repository:** https://github.com/priyadharshini-160/Twiggy_Genie

## ✨ Features

- **User Authentication:** User registration and login with bearer-token authentication.
- **Personalized Food Discovery:** Find dishes based on dietary preferences, location, and budget.
- **Allergen Awareness:** Consider user-specified allergen restrictions when recommending dishes.
- **Restaurant Search:** Discover restaurants based on user requirements.
- **Menu Exploration:** Retrieve restaurant menus and dish details.
- **Cart Management:** Add dishes and view cart details.
- **Order Preview:** Review order details and delivery estimates before confirmation.
- **Order Placement:** Place orders using confirmation-based checkout.
- **Order Management:** Track and cancel orders.
- **MCP Integration:** Connect the AI assistant with commerce capabilities through MCP tools.
- **Safety Guardrails:** Apply dietary, allergen, budget, and confirmation checks.

## 🛠️ Technology Stack

- **Backend:** Python, FastAPI
- **Frontend:** HTML, CSS, JavaScript
- **AI Integration:** Conversational Agent
- **Tool Integration:** Model Context Protocol (MCP)
- **Authentication:** Bearer Token Authentication
- **Data Storage:** SQLite
- **Deployment:** Render
- **Version Control:** Git and GitHub

## 🏗️ Project Architecture

The application follows a modular architecture consisting of:

1. **Frontend Layer:** Provides the user interface for chatting, browsing recommendations, and managing the cart.
2. **Backend Layer:** Handles authentication, user preferences, restaurant search, menu retrieval, cart operations, and order processing.
3. **MCP Server:** Exposes commerce operations through MCP tools.
4. **Dataset Layer:** Contains restaurant, menu, and sample intent data.
5. **Evaluation Layer:** Includes evaluation scripts and result files for testing agent behavior.

For more architectural details, refer to [ARCHITECTURE.md](ARCHITECTURE.md).

## 🔧 Installation and Setup

### 1. Clone the Repository

```bash
git clone https://github.com/priyadharshini-160/Twiggy_Genie.git
cd Twiggy_Genie/Twiggy_Genie_Full_Project/twiggy-genie
```

### 2. Create a Virtual Environment

```bash
py -m venv .venv
```

### 3. Activate the Environment

**Windows PowerShell:**

```powershell
.\.venv\Scripts\Activate.ps1
```

### 4. Install Dependencies

```bash
py -m pip install -r backend/requirements.txt
```

### 5. Run the Application

```bash
py -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

### 6. Open the Application

Visit:

http://127.0.0.1:8000

## 🔐 Authentication

The application supports user authentication and bearer-token-based API access.

The evaluation token endpoint is:

```http
POST /api/eval/token
```

Example request:

```json
{
  "diet": "veg",
  "allergens": [],
  "city": "Chennai",
  "budget": 300
}
```

The endpoint returns a user-specific authentication token.

## 🧰 MCP Tools

The project includes the following commerce tools:

| Tool | Purpose |
|---|---|
| `search_restaurants` | Search restaurants |
| `get_menu` | Retrieve restaurant menus |
| `add_to_cart` | Add dishes to cart |
| `view_cart` | View cart details |
| `preview_order` | Preview order before confirmation |
| `place_order` | Confirm and place an order |
| `track_order` | Track order status |
| `cancel_order` | Cancel an order |

## 🛡️ Safety and Guardrails

- Respect user dietary preferences.
- Apply allergen restrictions during food recommendations.
- Require additional confirmation for high-value orders.
- Use confirmation-based order placement.
- Protect authenticated API operations.

## 📁 Project Structure

```text
Twiggy_Genie/
└── Twiggy_Genie_Full_Project/
    └── twiggy-genie/
        ├── backend/
        │   ├── app.py
        │   └── requirements.txt
        ├── dataset/
        ├── frontend/
        │   ├── index.html
        │   ├── app.js
        │   └── styles.css
        ├── tests/
        ├── ARCHITECTURE.md
        ├── README.md
        ├── eval-results.json
        ├── evaluate.py
        └── twiggy.db
```

## 🧪 Evaluation

The project includes an evaluation script and evaluation results file to assess agent behavior and tool execution.

Run the evaluation script using:

```bash
py evaluate.py
```

## 🔮 Future Enhancements

- Improved natural language understanding.
- Voice-based food ordering.
- Multilingual conversational support.
- Group food ordering.
- Enhanced recommendation and evaluation capabilities.

## 👩‍💻 Developer

**Priyadharshini G**

GitHub: https://github.com/priyadharshini-160

## 📄 License

This project is developed as part of an AI-powered food ordering project challenge.
