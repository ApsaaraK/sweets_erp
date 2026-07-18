"""
finance/reports.py

Monthly P&L and COGS reporting functions. Pure functions, no views —
call these from finance views, the dashboard app, or a management shell.
"""

from decimal import Decimal

from django.db.models import Sum

from inventory.models import DispatchOrderItem, ProductionBatch

from .models import Expense, Income


def profit_and_loss(month: int, year: int) -> dict:
    """
    Returns {total_income, total_expenses, expense_breakdown, net_profit}
    for the given month/year. Expense breakdown is by category, so you
    can see Payroll vs Raw Material vs Other at a glance.
    """
    incomes = Income.objects.filter(date__month=month, date__year=year)
    expenses = Expense.objects.filter(date__month=month, date__year=year)

    total_income = incomes.aggregate(total=Sum("total_amount"))["total"] or Decimal("0")

    breakdown = {}
    for category, label in Expense.Category.choices:
        amount = expenses.filter(category=category).aggregate(total=Sum("amount"))["total"] or Decimal("0")
        breakdown[label] = amount

    total_expenses = sum(breakdown.values())

    return {
        "month": month,
        "year": year,
        "total_income": total_income,
        "expense_breakdown": breakdown,
        "total_expenses": total_expenses,
        "net_profit": total_income - total_expenses,
    }


def cogs_report(month: int, year: int) -> list:
    """
    Cost of goods sold per product for the given month, based on the
    ACTUAL production batch cost (raw materials consumed ÷ quantity
    produced — see ProductionBatch.cost_per_unit) applied to units sold
    via dispatch in that month.

    Returns a list of dicts: product, quantity_sold, total_revenue,
    total_cogs, gross_margin.
    """
    dispatch_items = (
        DispatchOrderItem.objects
        .filter(dispatch_order__dispatch_date__month=month, dispatch_order__dispatch_date__year=year,
                dispatch_order__status="DISPATCHED")
        .select_related("product", "dispatch_order")
    )

    results = {}
    for item in dispatch_items:
        product = item.product
        # Average cost-per-unit across this product's completed batches —
        # a simplification, since we don't track which specific batch
        # fulfilled which dispatch line. See assumptions below.
        completed_batches = ProductionBatch.objects.filter(product=product, status=ProductionBatch.Status.COMPLETED)
        if completed_batches.exists():
            avg_cost_per_unit = sum(b.cost_per_unit for b in completed_batches) / len(completed_batches)
        else:
            avg_cost_per_unit = Decimal("0")

        entry = results.setdefault(product.id, {
            "product": product,
            "quantity_sold": 0,
            "total_revenue": Decimal("0"),
            "total_cogs": Decimal("0"),
        })
        entry["quantity_sold"] += item.quantity
        entry["total_revenue"] += item.quantity * item.reference_unit_price
        entry["total_cogs"] += item.quantity * avg_cost_per_unit

    for entry in results.values():
        entry["gross_margin"] = entry["total_revenue"] - entry["total_cogs"]

    return list(results.values())


def dashboard_summary(month: int, year: int) -> dict:
    """
    Single call for the dashboard app: combines P&L and a COGS total
    into one compact dict, so dashboard views don't need to know about
    finance's internal report functions individually.
    """
    pnl = profit_and_loss(month, year)
    cogs = cogs_report(month, year)
    total_cogs = sum(entry["total_cogs"] for entry in cogs)

    return {
        "month": month,
        "year": year,
        "total_income": pnl["total_income"],
        "total_expenses": pnl["total_expenses"],
        "net_profit": pnl["net_profit"],
        "total_cogs": total_cogs,
        "gross_profit": pnl["total_income"] - total_cogs,
        "expense_breakdown": pnl["expense_breakdown"],
        "top_products_by_revenue": sorted(cogs, key=lambda e: e["total_revenue"], reverse=True)[:5],
    }