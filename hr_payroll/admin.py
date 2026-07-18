"""
hr_payroll/admin.py

Admin registrations tuned for daily HR use: filtering by department,
date, and status is the most common workflow, so those are prioritized
in list_filter across all three models.
"""

from django.contrib import admin

from .models import Attendance, Department, Employee, Leave


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "code")


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = (
        "employee_id",
        "full_name",
        "department",
        "designation",
        "employment_type",
        "is_active",
    )
    list_filter = ("department", "employment_type", "is_active")
    search_fields = ("employee_id", "full_name", "nic_number", "contact_number")
    readonly_fields = ("employee_id",)
    autocomplete_fields = ("user", "department")


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = (
        "employee",
        "date",
        "status",
        "clock_in_time",
        "clock_out_time",
        "overtime_hours",
        "source",
    )
    list_filter = ("status", "source", "date", "employee__department")
    search_fields = ("employee__employee_id", "employee__full_name")
    date_hierarchy = "date"
    autocomplete_fields = ("employee",)


@admin.register(Leave)
class LeaveAdmin(admin.ModelAdmin):
    list_display = ("employee", "leave_type", "start_date", "end_date", "status", "approved_by")
    list_filter = ("status", "leave_type", "start_date")
    search_fields = ("employee__employee_id", "employee__full_name")
    autocomplete_fields = ("employee", "approved_by")

"""hr_payroll/admin.py (additions)"""

from django.contrib import admin

from .models import LoanAdvance, Payslip, PayrollBatch, SalaryStructure


@admin.register(SalaryStructure)
class SalaryStructureAdmin(admin.ModelAdmin):
    list_display = ("employee", "basic_salary", "gross_allowances", "effective_from", "is_active")
    list_filter = ("is_active", "effective_from")
    search_fields = ("employee__employee_id", "employee__full_name")
    autocomplete_fields = ("employee",)


@admin.register(LoanAdvance)
class LoanAdvanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "total_amount", "monthly_installment", "remaining_balance", "is_active")
    list_filter = ("is_active",)
    search_fields = ("employee__employee_id", "employee__full_name")
    autocomplete_fields = ("employee",)


@admin.register(PayrollBatch)
class PayrollBatchAdmin(admin.ModelAdmin):
    list_display = ("month", "year", "status", "total_company_cost", "generated_date", "run_by")
    list_filter = ("status", "year")
    search_fields = ("month", "year")


@admin.register(Payslip)
class PayslipAdmin(admin.ModelAdmin):
    list_display = (
        "employee", "month", "year", "gross_salary", "total_deductions",
        "net_salary", "status",
    )
    list_filter = ("status", "year", "month", "employee__department")
    search_fields = ("employee__employee_id", "employee__full_name")
    autocomplete_fields = ("employee", "payroll_batch")
    readonly_fields = (
        "gross_salary", "overtime_pay", "no_pay_deduction", "loan_deduction",
        "epf_employee", "epf_employer", "etf_employer", "total_deductions", "net_salary",
    )    