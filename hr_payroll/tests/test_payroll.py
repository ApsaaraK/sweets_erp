from datetime import date
from decimal import Decimal

from django.test import TestCase

from hr_payroll.models import Attendance, Department, Employee, SalaryStructure, generate_payslip


class PayrollCalculationTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(code="PRODUCTION", name="Production")
        self.employee = Employee.objects.create(
            full_name="Test Employee", nic_number="123456789V",
            contact_number="0771234567", date_of_birth=date(1990, 1, 1), date_joined=date(2024, 1, 1),
            department=self.department, designation="Operator",
            employment_type=Employee.EmploymentType.PERMANENT, basic_salary=Decimal("50000.00"),
        )
        SalaryStructure.objects.create(
            employee=self.employee, basic_salary=Decimal("50000.00"),
            transport_allowance=Decimal("2000.00"), meal_allowance=Decimal("1000.00"),
            effective_from=date(2026, 1, 1),
        )
        for day in range(1, 21):
            Attendance.objects.create(employee=self.employee, date=date(2026, 7, day), status=Attendance.Status.PRESENT)
        Attendance.objects.create(employee=self.employee, date=date(2026, 7, 21), status=Attendance.Status.ABSENT)

    def test_epf_employee_is_eight_percent_of_basic(self):
        payslip = generate_payslip(self.employee, month=7, year=2026)
        self.assertEqual(payslip.epf_employee, Decimal("4000.00"))

    def test_epf_employer_is_twelve_percent_of_basic(self):
        payslip = generate_payslip(self.employee, month=7, year=2026)
        self.assertEqual(payslip.epf_employer, Decimal("6000.00"))

    def test_no_pay_deduction_reflects_absent_day(self):
        payslip = generate_payslip(self.employee, month=7, year=2026)
        expected_per_day = (Decimal("50000.00") / 31).quantize(Decimal("0.01"))
        self.assertAlmostEqual(payslip.no_pay_deduction, expected_per_day, delta=Decimal("0.02"))

    def test_net_salary_excludes_employer_contributions(self):
        payslip = generate_payslip(self.employee, month=7, year=2026)
        expected_net = payslip.gross_salary - payslip.epf_employee - payslip.loan_deduction
        self.assertEqual(payslip.net_salary, expected_net)