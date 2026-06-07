"""
Database catalog module - provides catalog data for LLM intent validation.
Catalog describes available database modules and their purposes.
"""

# Catalog data - 8 main business domains with purposes
CATALOG_DATA = [
    {
        "name": "B2B Commerce",
        "description": "B2B commerce, approvals, partner channels, campaign orchestration",
        "purpose": "Manage partner selling models, store onboarding/approval, and campaign execution"
    },
    {
        "name": "Product Catalog",
        "description": "Product catalog and merchandising",
        "purpose": "Manage books/products, classification, content, and product structure"
    },
    {
        "name": "Customer Management",
        "description": "Customer and account management",
        "purpose": "Manage customers, business accounts, users, addresses, and preferences"
    },
    {
        "name": "Cart & Checkout",
        "description": "Cart, pricing, and checkout",
        "purpose": "Manage basket creation, pricing logic, taxes, and checkout preparation"
    },
    {
        "name": "Orders & Payments",
        "description": "Orders, payments, invoices, returns",
        "purpose": "Manage order lifecycle and financial transactions"
    },
    {
        "name": "Inventory & Fulfillment",
        "description": "Inventory, fulfillment, shipment, procurement",
        "purpose": "Manage stock, warehouse operations, shipping, and supply-side flow"
    },
    {
        "name": "Engagement & Support",
        "description": "Engagement, support, audit, notifications",
        "purpose": "Manage reviews, communications, tickets, and operational traceability"
    },
    {
        "name": "Promotions & Loyalty",
        "description": "Promotions, loyalty, gift cards, memberships",
        "purpose": "Manage incentives, retention programs, and recurring benefits"
    }
]


def get_database_catalog_text() -> str:
    """
    Returns the database catalog as formatted text for LLM context.
    
    Returns:
        Formatted string with all modules and their purposes
    """
    lines = ["AVAILABLE DATABASE MODULES:\n"]
    
    for i, module in enumerate(CATALOG_DATA, 1):
        lines.append(f"{i}. {module['name']}")
        lines.append(f"   {module['description']}")
        lines.append(f"   Purpose: {module['purpose']}")
        lines.append("")
    
    return "\n".join(lines)


def get_relevant_modules(user_question: str) -> list[str]:
    """
    Identify relevant database modules based on user question keywords.
    
    Args:
        user_question: User's natural language question
    
    Returns:
        List of relevant module names
    """
    question_lower = user_question.lower()
    relevant = []
    
    # Keyword mapping to modules
    keyword_mapping = {
        "B2B Commerce": ["partner", "channel", "approval", "b2b", "selling"],
        "Product Catalog": ["product", "book", "catalog", "merchandise", "category", "classification"],
        "Customer Management": ["customer", "user", "account", "address", "preference"],
        "Cart & Checkout": ["cart", "basket", "checkout", "pricing", "price", "tax"],
        "Orders & Payments": ["order", "payment", "invoice", "return", "financial"],
        "Inventory & Fulfillment": ["inventory", "warehouse", "shipment", "shipping", "procurement", "stock"],
        "Engagement & Support": ["review", "ticket", "support", "communication", "notification", "audit"],
        "Promotions & Loyalty": ["promotion", "loyalty", "gift card", "membership", "incentive"]
    }
    
    for module, keywords in keyword_mapping.items():
        for keyword in keywords:
            if keyword in question_lower:
                if module not in relevant:
                    relevant.append(module)
                break
    
    return relevant
