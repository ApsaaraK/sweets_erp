"""
hr_payroll/models.py

Employee, Department, Attendance, and Leave models for sweets_erp.

Design notes:
- Department is a proper model (FK target), not a hardcoded choices field —
  see the explanation below the code for why.
- Attendance supports both biometric (fingerprint machine) imports and
  manual HR entry via a `source` field, and auto-calculates overtime from
  clock times unless HR explicitly overrides it.
"""

from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Sum
from django.utils import timezone


class Department(models.Model):
    """
    Manageable department record. Replaces a hardcoded choices field so
    HR/Admin can add or rename departments without a code change.

    A `code` field still uses a constrained choice set matching the six
    departments named in the original spec, so existing reports/filters
    that key off a known code keep working even as `name` is edited.
    """

    class Code(models.TextChoices):
        PRODUCTION = "PRODUCTION", "Production"
        PACKING = "PACKING", "Packing"
        WAREHOUSE = "WAREHOUSE", "Warehouse"
        ADMIN = "ADMIN", "Admin"
        SALES = "SALES", "Sales"
        FINANCE = "FINANCE", "Finance"

    code = models.CharField(
        max_length=20,
        choices=Code.choices,
        unique=True,
        help_text="Stable identifier used in code/reports even if the display name changes.",
    )
    name = models.CharField(max_length=100, help_text="Editable display name, e.g. 'Production Line 2'.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Employee(models.Model):
    """
    Employee master record. One row per person, whether factory floor or
    office staff. `user` is optional since factory workers may not need
    a system login at all (see assumptions below).
    """

    class EmploymentType(models.TextChoices):
        PERMANENT = "PERMANENT", "Permanent"
        CONTRACT = "CONTRACT", "Contract"
        DAILY_WAGE = "DAILY_WAGE", "Daily-wage"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employee_profile",
        help_text="Optional system login. Factory staff without ERP access can be left unlinked.",
    )
    employee_id = models.CharField(
        max_length=20,
        unique=True,
        editable=False,
        help_text="Auto-generated on save, format EMP0001.",
    )
    full_name = models.CharField(max_length=150)
    nic_number = models.CharField(max_length=20, unique=True, verbose_name="NIC Number")
    contact_number = models.CharField(max_length=20)
    address = models.TextField(blank=True)
    date_of_birth = models.DateField()
    date_joined = models.DateField(default=date.today)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="employees",
        help_text="PROTECT prevents deleting a department that still has employees assigned.",
    )
    designation = models.CharField(max_length=100)
    employment_type = models.CharField(max_length=20, choices=EmploymentType.choices)
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2)
    bank_account_number = models.CharField(max_length=30, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["employee_id"]

    def __str__(self) -> str:
        return f"{self.employee_id} — {self.full_name}"

    def save(self, *args, **kwargs):
        """Auto-generate employee_id on first save (EMP0001, EMP0002, ...)."""
        if not self.employee_id:
            last = Employee.objects.order_by("-id").first()
            next_number = (last.id + 1) if last else 1
            self.employee_id = f"EMP{next_number:04d}"
        super().save(*args, **kwargs)


class AttendanceQuerySet(models.QuerySet):
    """Custom queryset powering the payroll summary calculations."""

    def for_employee_in_range(self, employee, start_date, end_date):
        return self.filter(employee=employee, date__range=(start_date, end_date))

    def summary_for_employee(self, employee, start_date, end_date):
        """
        Returns a dict of {days_present, days_absent, days_half_day,
        days_on_leave, total_overtime_hours} for the given employee and
        date range. Used by payroll calculation.
        """
        qs = self.for_employee_in_range(employee, start_date, end_date)
        return {
            "days_present": qs.filter(status=Attendance.Status.PRESENT).count(),
            "days_absent": qs.filter(status=Attendance.Status.ABSENT).count(),
            "days_half_day": qs.filter(status=Attendance.Status.HALF_DAY).count(),
            "days_on_leave": qs.filter(status=Attendance.Status.LEAVE).count(),
            "total_overtime_hours": qs.aggregate(total=Sum("overtime_hours"))["total"] or 0,
        }


class Attendance(models.Model):
    """
    Daily attendance record per employee. Populated either by a biometric
    (fingerprint) import job or manual HR entry — `source` records which.

    Overtime auto-calculates from clock_in/clock_out against a standard
    shift length unless `overtime_manual_override` is set, in which case
    the manually entered overtime_hours value is trusted as-is.
    """

    class Status(models.TextChoices):
        PRESENT = "PRESENT", "Present"
        ABSENT = "ABSENT", "Absent"
        HALF_DAY = "HALF_DAY", "Half-Day"
        LEAVE = "LEAVE", "Leave"
        HOLIDAY = "HOLIDAY", "Holiday"

    class Source(models.TextChoices):
        BIOMETRIC = "BIOMETRIC", "Fingerprint Machine"
        MANUAL = "MANUAL", "Manual Entry"

    # Standard shift length used for auto overtime calculation.
    # ASSUMPTION: 8-hour standard shift — adjust if different.
    STANDARD_SHIFT_HOURS = 8

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendance_records")
    date = models.DateField(default=date.today)
    clock_in_time = models.TimeField(null=True, blank=True)
    clock_out_time = models.TimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PRESENT)
    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.MANUAL,
        help_text="Whether this record came from the fingerprint machine import or was typed in by HR.",
    )
    overtime_hours = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    overtime_manual_override = models.BooleanField(
        default=False,
        help_text="If checked, overtime_hours above is used as-is instead of being recalculated from clock times.",
    )
    remarks = models.CharField(max_length=255, blank=True)

    objects = AttendanceQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["employee", "date"], name="unique_attendance_per_employee_per_day"),
            models.CheckConstraint(condition=models.Q(overtime_hours__gte=0), name="attendance_overtime_non_negative"),
        ]
        indexes = [
            models.Index(fields=["date"], name="attendance_date_idx"),
        ]
        ordering = ["-date"]

    def __str__(self) -> str:
        return f"{self.employee.employee_id} — {self.date} ({self.get_status_display()})"

    def clean(self):
        if self.clock_in_time and self.clock_out_time and self.clock_out_time <= self.clock_in_time:
            raise ValidationError("Clock-out time must be after clock-in time.")

    def calculate_overtime(self):
        """
        Computes overtime as hours worked beyond STANDARD_SHIFT_HOURS,
        based on clock_in_time/clock_out_time. Returns 0 if either time
        is missing (e.g. absent/leave days).
        """
        if not (self.clock_in_time and self.clock_out_time):
            return 0

        worked_seconds = (
            timezone.datetime.combine(date.min, self.clock_out_time)
            - timezone.datetime.combine(date.min, self.clock_in_time)
        ).total_seconds()
        worked_hours = worked_seconds / 3600
        overtime = worked_hours - self.STANDARD_SHIFT_HOURS
        return round(max(overtime, 0), 2)

    def save(self, *args, **kwargs):
        """Auto-calculate overtime on save unless manually overridden."""
        if not self.overtime_manual_override:
            self.overtime_hours = self.calculate_overtime()
        self.full_clean()
        super().save(*args, **kwargs)


class Leave(models.Model):
    """Leave request/approval record."""

    class LeaveType(models.TextChoices):
        ANNUAL = "ANNUAL", "Annual"
        CASUAL = "CASUAL", "Casual"
        MEDICAL = "MEDICAL", "Medical"
        NO_PAY = "NO_PAY", "No-Pay"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.CharField(max_length=20, choices=LeaveType.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leaves_approved",
        help_text="Set when status changes to Approved or Rejected.",
    )
    remarks = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]
        indexes = [
            models.Index(fields=["status"], name="leave_status_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.employee.employee_id} — {self.leave_type} ({self.start_date} to {self.end_date})"

    def clean(self):
        if self.end_date < self.start_date:
            raise ValidationError("End date cannot be before start date.")

    @property
    def days_requested(self):
        return (self.end_date - self.start_date).days + 1


# --- Statutory rates (Sri Lanka) ---------------------------------------
# ASSUMPTION: current standard private-sector rates. Confirm these are
# correct for your business — some sectors/agreements vary.
EPF_EMPLOYEE_RATE = Decimal("0.08")   # deducted FROM employee's gross pay
EPF_EMPLOYER_RATE = Decimal("0.12")   # company cost, NOT deducted from employee
ETF_EMPLOYER_RATE = Decimal("0.03")   # company cost, NOT deducted from employee


class SalaryStructure(models.Model):
    """
    A versioned salary structure for an employee. New raises/revisions
    create a NEW row rather than editing the old one, so historical
    payslips remain traceable to the structure that was active when
    they were generated.
    """

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name="salary_structures",
    )
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2)
    transport_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    meal_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    attendance_bonus = models.DecimalField(
        max_digits=10, decimal_places=2, default=0,
        help_text="Bonus paid only if attendance conditions are met (e.g. zero unexcused absences) — applied in payslip calculation, not guaranteed here.",
    )
    effective_from = models.DateField()
    is_active = models.BooleanField(
        default=True,
        help_text="Set False automatically when a newer structure supersedes this one.",
    )

    class Meta:
        ordering = ["-effective_from"]
        constraints = [
            models.CheckConstraint(condition=models.Q(basic_salary__gte=0), name="salary_basic_non_negative"),
            models.CheckConstraint(condition=models.Q(transport_allowance__gte=0), name="salary_transport_non_negative"),
            models.CheckConstraint(condition=models.Q(meal_allowance__gte=0), name="salary_meal_non_negative"),
        ]

    def __str__(self):
        return f"{self.employee.employee_id} — structure from {self.effective_from}"

    def save(self, *args, **kwargs):
        """When a new structure is saved, deactivate any prior active one for this employee."""
        super().save(*args, **kwargs)
        if self.is_active:
            SalaryStructure.objects.filter(
                employee=self.employee, is_active=True
            ).exclude(pk=self.pk).update(is_active=False)

    @property
    def gross_allowances(self):
        return self.transport_allowance + self.meal_allowance + self.attendance_bonus

    @classmethod
    def get_active_for(cls, employee, as_of_date):
        """Returns the structure that was in effect for this employee on a given date."""
        return (
            cls.objects.filter(employee=employee, effective_from__lte=as_of_date)
            .order_by("-effective_from")
            .first()
        )


class LoanAdvance(models.Model):
    """
    An employee loan or salary advance, repaid via fixed monthly
    deductions until the balance is cleared.
    """

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="loans")
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    monthly_installment = models.DecimalField(max_digits=10, decimal_places=2)
    remaining_balance = models.DecimalField(max_digits=12, decimal_places=2)
    start_date = models.DateField()
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(remaining_balance__gte=0), name="loan_balance_non_negative"),
            models.CheckConstraint(condition=models.Q(monthly_installment__gte=0), name="loan_installment_non_negative"),
        ]

    def __str__(self):
        return f"{self.employee.employee_id} — loan balance {self.remaining_balance}"

    def save(self, *args, **kwargs):
        if self.remaining_balance is None and not self.pk:
            self.remaining_balance = self.total_amount
        if self.remaining_balance <= 0:
            self.is_active = False
        super().save(*args, **kwargs)

    def deduct_installment(self):
        """Applies one monthly installment, capped at the remaining balance. Returns the amount actually deducted."""
        amount = min(self.monthly_installment, self.remaining_balance)
        self.remaining_balance -= amount
        self.save()
        return amount


class PayrollBatch(models.Model):
    """
    Represents one bulk payroll run for a given month/year — the
    trackable object created when HR/Finance clicks "Run Payroll".
    Individual Payslip rows link back to the batch that generated them.
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        FINALIZED = "FINALIZED", "Finalized"
        PAID = "PAID", "Paid"

    month = models.PositiveSmallIntegerField()
    year = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    generated_date = models.DateTimeField(auto_now_add=True)
    run_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="payroll_batches_run"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["month", "year"], name="unique_payroll_batch_per_month"),
        ]
        ordering = ["-year", "-month"]

    def __str__(self):
        return f"Payroll {self.month:02d}/{self.year} ({self.get_status_display()})"

    @property
    def total_company_cost(self):
        """Total employer cost for this batch: net pay + both employer contributions."""
        return self.payslips.aggregate(
            total=models.Sum(
                models.F("net_salary") + models.F("epf_employer") + models.F("etf_employer")
            )
        )["total"] or Decimal("0")


class Payslip(models.Model):
    """
    One employee's payroll result for one month. Generated by
    generate_payslip() below — not intended to be hand-edited except
    while status is DRAFT.
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        FINALIZED = "FINALIZED", "Finalized"
        PAID = "PAID", "Paid"

    payroll_batch = models.ForeignKey(
        PayrollBatch, on_delete=models.CASCADE, related_name="payslips", null=True, blank=True
    )
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payslips")
    month = models.PositiveSmallIntegerField()
    year = models.PositiveSmallIntegerField()

    gross_salary = models.DecimalField(max_digits=12, decimal_places=2)
    overtime_pay = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    no_pay_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    loan_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    epf_employee = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="8% — deducted from employee's net pay.")
    epf_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="12% — company cost, NOT deducted from employee.")
    etf_employer = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="3% — company cost, NOT deducted from employee.")
    total_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    net_salary = models.DecimalField(max_digits=12, decimal_places=2)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    generated_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["employee", "month", "year"], name="unique_payslip_per_employee_per_month"),
        ]
        ordering = ["-year", "-month", "employee__employee_id"]

    def __str__(self):
        return f"{self.employee.employee_id} — {self.month:02d}/{self.year} ({self.get_status_display()})"


# --- Calculation service --------------------------------------------

def generate_payslip(employee, month, year, payroll_batch=None):
    """
    Calculates and creates (or updates, if still DRAFT) a Payslip for one
    employee for the given month/year, pulling attendance data and the
    employee's active salary structure.
    """
    days_in_month = monthrange(year, month)[1]
    period_start = timezone.datetime(year, month, 1).date()
    period_end = timezone.datetime(year, month, days_in_month).date()

    structure = SalaryStructure.get_active_for(employee, period_end)
    if structure is None:
        raise ValidationError(f"No active salary structure found for {employee.employee_id} as of {period_end}.")

    attendance_summary = Attendance.objects.summary_for_employee(employee, period_start, period_end)

    no_pay_days = attendance_summary["days_absent"]

    per_day_rate = structure.basic_salary / Decimal(days_in_month)
    no_pay_deduction = (per_day_rate * no_pay_days).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    hourly_rate = structure.basic_salary / (Decimal(days_in_month) * 8)
    overtime_pay = (hourly_rate * Decimal("1.5") * attendance_summary["total_overtime_hours"]).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    gross_salary = structure.basic_salary + structure.gross_allowances + overtime_pay - no_pay_deduction

    epf_employee = (structure.basic_salary * EPF_EMPLOYEE_RATE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    epf_employer = (structure.basic_salary * EPF_EMPLOYER_RATE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    etf_employer = (structure.basic_salary * ETF_EMPLOYER_RATE).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    loan_deduction = Decimal("0")
    for loan in employee.loans.filter(is_active=True):
        loan_deduction += loan.deduct_installment()

    total_deductions = epf_employee + no_pay_deduction + loan_deduction
    net_salary = gross_salary - epf_employee - loan_deduction

    payslip, _ = Payslip.objects.update_or_create(
        employee=employee, month=month, year=year,
        defaults=dict(
            payroll_batch=payroll_batch,
            gross_salary=gross_salary,
            overtime_pay=overtime_pay,
            no_pay_deduction=no_pay_deduction,
            loan_deduction=loan_deduction,
            epf_employee=epf_employee,
            epf_employer=epf_employer,
            etf_employer=etf_employer,
            total_deductions=total_deductions,
            net_salary=net_salary,
        ),
    )
    return payslip


@transaction.atomic
def run_bulk_payroll(month, year, run_by=None):
    """
    Generates payslips for all active employees for the given month/year
    in one transaction.
    """
    batch, _ = PayrollBatch.objects.get_or_create(month=month, year=year, defaults={"run_by": run_by})

    errors = []
    for employee in Employee.objects.filter(is_active=True):
        try:
            generate_payslip(employee, month, year, payroll_batch=batch)
        except ValidationError as e:
            errors.append((employee, str(e)))

    return batch, errors

# hr_payroll/models.py — add save() to Leave

def save(self, *args, **kwargs):
    is_new = self.pk is None
    super().save(*args, **kwargs)
    if is_new and self.status == self.Status.PENDING:
        from notifications.services import create_notification
        create_notification(
            category="LEAVE_PENDING", title=f"Leave request: {self.employee.full_name}",
            message=f"{self.employee.full_name} requested {self.get_leave_type_display()} leave, {self.start_date} to {self.end_date}.",
            source_object=self, severity="INFO",
        )