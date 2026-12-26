-- demo_db: the data users ask questions about. Run by app.seed as demo_owner.
-- Every table and column has a comment; the comments go into the LLM prompt.
-- All data is synthetic and is a snapshot as of 2025-06-30.

DROP SCHEMA IF EXISTS lending CASCADE;
DROP SCHEMA IF EXISTS store CASCADE;
CREATE SCHEMA lending;
CREATE SCHEMA store;
COMMENT ON SCHEMA lending IS 'Synthetic Indian retail lending book (amounts in INR), snapshot as of 2025-06-30';
COMMENT ON SCHEMA store IS 'Synthetic Indian online store (amounts in INR), snapshot as of 2025-06-30';

-- ============================ lending ============================

CREATE TABLE lending.branches (
  branch_id   integer PRIMARY KEY,
  branch_code text NOT NULL UNIQUE,
  name        text NOT NULL,
  city        text NOT NULL,
  state       text NOT NULL,
  region      text NOT NULL CHECK (region IN ('North', 'South', 'East', 'West')),
  opened_on   date NOT NULL
);
COMMENT ON TABLE lending.branches IS 'Bank branches that originate and service loans';
COMMENT ON COLUMN lending.branches.branch_id IS 'Primary key';
COMMENT ON COLUMN lending.branches.branch_code IS 'Short public branch code, e.g. MUM-001';
COMMENT ON COLUMN lending.branches.name IS 'Branch display name';
COMMENT ON COLUMN lending.branches.city IS 'City where the branch is located';
COMMENT ON COLUMN lending.branches.state IS 'Indian state where the branch is located';
COMMENT ON COLUMN lending.branches.region IS 'Zone of India: North, South, East or West';
COMMENT ON COLUMN lending.branches.opened_on IS 'Date the branch opened';

CREATE TABLE lending.borrowers (
  borrower_id        integer PRIMARY KEY,
  full_name          text NOT NULL,
  gender             text NOT NULL CHECK (gender IN ('male', 'female', 'other')),
  date_of_birth      date NOT NULL,
  city               text NOT NULL,
  state              text NOT NULL,
  occupation         text NOT NULL,
  monthly_income_inr numeric(12, 2) NOT NULL,
  credit_score       integer NOT NULL CHECK (credit_score BETWEEN 300 AND 900),
  kyc_verified       boolean NOT NULL,
  home_branch_id     integer NOT NULL REFERENCES lending.branches,
  created_at         timestamp NOT NULL,
  notes              text
);
COMMENT ON TABLE lending.borrowers IS 'People who have taken one or more loans';
COMMENT ON COLUMN lending.borrowers.borrower_id IS 'Primary key';
COMMENT ON COLUMN lending.borrowers.full_name IS 'Borrower full name';
COMMENT ON COLUMN lending.borrowers.gender IS 'male, female or other';
COMMENT ON COLUMN lending.borrowers.date_of_birth IS 'Date of birth; age = years between this and 2025-06-30';
COMMENT ON COLUMN lending.borrowers.city IS 'City of residence';
COMMENT ON COLUMN lending.borrowers.state IS 'Indian state of residence';
COMMENT ON COLUMN lending.borrowers.occupation IS 'One of: salaried, self_employed, business_owner, farmer, retired';
COMMENT ON COLUMN lending.borrowers.monthly_income_inr IS 'Declared monthly income in INR';
COMMENT ON COLUMN lending.borrowers.credit_score IS 'Bureau credit score from 300 (worst) to 900 (best)';
COMMENT ON COLUMN lending.borrowers.kyc_verified IS 'True if identity documents (KYC) have been verified';
COMMENT ON COLUMN lending.borrowers.home_branch_id IS 'Branch where the borrower was onboarded; references branches';
COMMENT ON COLUMN lending.borrowers.created_at IS 'When the borrower record was created';
COMMENT ON COLUMN lending.borrowers.notes IS 'Free-text note written by a loan officer';

CREATE TABLE lending.loans (
  loan_id                   integer PRIMARY KEY,
  loan_number               text NOT NULL UNIQUE,
  borrower_id               integer NOT NULL REFERENCES lending.borrowers,
  branch_id                 integer NOT NULL REFERENCES lending.branches,
  product                   text NOT NULL CHECK (product IN ('gold', 'two_wheeler', 'msme', 'personal', 'home')),
  principal_inr             numeric(14, 2) NOT NULL,
  interest_rate_pct         numeric(5, 2) NOT NULL,
  tenure_months             integer NOT NULL,
  emi_inr                   numeric(12, 2) NOT NULL,
  disbursed_on              date NOT NULL,
  maturity_date             date NOT NULL,
  status                    text NOT NULL CHECK (status IN ('active', 'closed', 'defaulted', 'written_off')),
  days_past_due             integer NOT NULL,
  outstanding_principal_inr numeric(14, 2) NOT NULL,
  closed_on                 date
);
CREATE INDEX ON lending.loans (borrower_id);
CREATE INDEX ON lending.loans (branch_id);
CREATE INDEX ON lending.loans (disbursed_on);
COMMENT ON TABLE lending.loans IS 'One row per loan disbursed to a borrower. Overdue, delinquent, NPA and default questions use days_past_due and status';
COMMENT ON COLUMN lending.loans.loan_id IS 'Primary key';
COMMENT ON COLUMN lending.loans.loan_number IS 'Public loan account number, e.g. LN0000123';
COMMENT ON COLUMN lending.loans.borrower_id IS 'Borrower who took the loan; references borrowers';
COMMENT ON COLUMN lending.loans.branch_id IS 'Branch that disbursed the loan; references branches';
COMMENT ON COLUMN lending.loans.product IS 'Loan product: gold, two_wheeler, msme (small business), personal or home';
COMMENT ON COLUMN lending.loans.principal_inr IS 'Amount disbursed in INR (1 lakh = 100000, 1 crore = 10000000)';
COMMENT ON COLUMN lending.loans.interest_rate_pct IS 'Annual interest rate in percent, e.g. 11.50';
COMMENT ON COLUMN lending.loans.tenure_months IS 'Agreed loan length in months';
COMMENT ON COLUMN lending.loans.emi_inr IS 'Equated monthly instalment (EMI) in INR';
COMMENT ON COLUMN lending.loans.disbursed_on IS 'Date the money was paid out';
COMMENT ON COLUMN lending.loans.maturity_date IS 'Date the last instalment is due';
COMMENT ON COLUMN lending.loans.status IS 'active (being repaid), closed (fully repaid), defaulted (90+ days overdue, still recoverable) or written_off (loss booked)';
COMMENT ON COLUMN lending.loans.days_past_due IS 'Days the oldest unpaid instalment is overdue as of 2025-06-30; 0 means current. 90 or more is a non-performing asset (NPA)';
COMMENT ON COLUMN lending.loans.outstanding_principal_inr IS 'Principal still owed as of 2025-06-30; 0 for closed loans';
COMMENT ON COLUMN lending.loans.closed_on IS 'Date the loan was fully repaid; NULL unless status is closed';

CREATE TABLE lending.repayments (
  repayment_id   bigint PRIMARY KEY,
  loan_id        integer NOT NULL REFERENCES lending.loans,
  installment_no integer NOT NULL,
  due_date       date NOT NULL,
  amount_due_inr numeric(12, 2) NOT NULL,
  paid_on        date,
  amount_paid_inr numeric(12, 2) NOT NULL,
  payment_mode   text CHECK (payment_mode IN ('upi', 'nach', 'neft', 'cash', 'cheque')),
  late_fee_inr   numeric(10, 2) NOT NULL,
  UNIQUE (loan_id, installment_no)
);
CREATE INDEX ON lending.repayments (due_date);
COMMENT ON TABLE lending.repayments IS 'One row per monthly instalment (EMI) that has fallen due on or before 2025-06-30: payments collected, late fees and missed payments';
COMMENT ON COLUMN lending.repayments.repayment_id IS 'Primary key';
COMMENT ON COLUMN lending.repayments.loan_id IS 'Loan this instalment belongs to; references loans';
COMMENT ON COLUMN lending.repayments.installment_no IS 'Instalment number, starting at 1';
COMMENT ON COLUMN lending.repayments.due_date IS 'Date the instalment was due';
COMMENT ON COLUMN lending.repayments.amount_due_inr IS 'Amount due for this instalment in INR (the EMI)';
COMMENT ON COLUMN lending.repayments.paid_on IS 'Date it was paid; NULL if still unpaid';
COMMENT ON COLUMN lending.repayments.amount_paid_inr IS 'Amount actually paid in INR; 0 if unpaid';
COMMENT ON COLUMN lending.repayments.payment_mode IS 'upi, nach (auto-debit), neft, cash or cheque; NULL if unpaid';
COMMENT ON COLUMN lending.repayments.late_fee_inr IS 'Late fee charged in INR; 0 if paid on time';

CREATE TABLE lending.collateral (
  collateral_id       integer PRIMARY KEY,
  loan_id             integer NOT NULL REFERENCES lending.loans,
  collateral_type     text NOT NULL CHECK (collateral_type IN ('gold_jewellery', 'vehicle', 'property', 'machinery')),
  description         text NOT NULL,
  appraised_value_inr numeric(14, 2) NOT NULL,
  appraised_on        date NOT NULL
);
CREATE INDEX ON lending.collateral (loan_id);
COMMENT ON TABLE lending.collateral IS 'Assets pledged against secured loans (gold, two_wheeler, home and some msme loans); personal loans have none';
COMMENT ON COLUMN lending.collateral.collateral_id IS 'Primary key';
COMMENT ON COLUMN lending.collateral.loan_id IS 'Loan this asset secures; references loans';
COMMENT ON COLUMN lending.collateral.collateral_type IS 'gold_jewellery, vehicle, property or machinery';
COMMENT ON COLUMN lending.collateral.description IS 'Free-text description of the asset';
COMMENT ON COLUMN lending.collateral.appraised_value_inr IS 'Value at appraisal in INR; loan-to-value = principal / this value';
COMMENT ON COLUMN lending.collateral.appraised_on IS 'Date the asset was valued';

-- ============================ store ============================

CREATE TABLE store.customers (
  customer_id integer PRIMARY KEY,
  full_name   text NOT NULL,
  email       text NOT NULL UNIQUE,
  city        text NOT NULL,
  state       text NOT NULL,
  signed_up_at timestamp NOT NULL,
  is_prime    boolean NOT NULL,
  notes       text
);
COMMENT ON TABLE store.customers IS 'Registered shoppers';
COMMENT ON COLUMN store.customers.customer_id IS 'Primary key';
COMMENT ON COLUMN store.customers.full_name IS 'Customer full name';
COMMENT ON COLUMN store.customers.email IS 'Login email (synthetic, example.com domain)';
COMMENT ON COLUMN store.customers.city IS 'Delivery city';
COMMENT ON COLUMN store.customers.state IS 'Indian state of the delivery address';
COMMENT ON COLUMN store.customers.signed_up_at IS 'When the account was created';
COMMENT ON COLUMN store.customers.is_prime IS 'True if the customer has a paid membership with free delivery';
COMMENT ON COLUMN store.customers.notes IS 'Free-text delivery note entered by the customer';

CREATE TABLE store.products (
  product_id   integer PRIMARY KEY,
  sku          text NOT NULL UNIQUE,
  name         text NOT NULL,
  category     text NOT NULL,
  brand        text NOT NULL,
  price_inr    numeric(10, 2) NOT NULL,
  cost_inr     numeric(10, 2) NOT NULL,
  is_active    boolean NOT NULL,
  description  text NOT NULL
);
COMMENT ON TABLE store.products IS 'Items for sale';
COMMENT ON COLUMN store.products.product_id IS 'Primary key';
COMMENT ON COLUMN store.products.sku IS 'Stock keeping unit code';
COMMENT ON COLUMN store.products.name IS 'Product name';
COMMENT ON COLUMN store.products.category IS 'One of: electronics, home_kitchen, fashion, books, beauty, grocery, sports';
COMMENT ON COLUMN store.products.brand IS 'Brand name';
COMMENT ON COLUMN store.products.price_inr IS 'Current list price in INR';
COMMENT ON COLUMN store.products.cost_inr IS 'Unit cost to the store in INR; margin = price - cost';
COMMENT ON COLUMN store.products.is_active IS 'False if the product is no longer sold';
COMMENT ON COLUMN store.products.description IS 'Free-text marketing description written by the seller';

CREATE TABLE store.orders (
  order_id        integer PRIMARY KEY,
  customer_id     integer NOT NULL REFERENCES store.customers,
  ordered_at      timestamp NOT NULL,
  status          text NOT NULL CHECK (status IN ('placed', 'shipped', 'delivered', 'cancelled', 'returned')),
  payment_method  text NOT NULL CHECK (payment_method IN ('upi', 'card', 'cod', 'netbanking', 'wallet')),
  shipping_fee_inr numeric(8, 2) NOT NULL,
  total_inr       numeric(12, 2) NOT NULL
);
CREATE INDEX ON store.orders (customer_id);
CREATE INDEX ON store.orders (ordered_at);
COMMENT ON TABLE store.orders IS 'One row per checkout (a sale). Revenue or sales = sum of total_inr, usually excluding cancelled orders';
COMMENT ON COLUMN store.orders.order_id IS 'Primary key';
COMMENT ON COLUMN store.orders.customer_id IS 'Customer who placed the order; references customers';
COMMENT ON COLUMN store.orders.ordered_at IS 'When the order was placed';
COMMENT ON COLUMN store.orders.status IS 'placed, shipped, delivered, cancelled or returned';
COMMENT ON COLUMN store.orders.payment_method IS 'upi, card, cod (cash on delivery), netbanking or wallet';
COMMENT ON COLUMN store.orders.shipping_fee_inr IS 'Delivery charge in INR; 0 for prime customers';
COMMENT ON COLUMN store.orders.total_inr IS 'Sum of order_items line totals plus shipping fee, in INR';

CREATE TABLE store.order_items (
  order_item_id  integer PRIMARY KEY,
  order_id       integer NOT NULL REFERENCES store.orders,
  product_id     integer NOT NULL REFERENCES store.products,
  quantity       integer NOT NULL CHECK (quantity > 0),
  unit_price_inr numeric(10, 2) NOT NULL,
  discount_inr   numeric(10, 2) NOT NULL,
  line_total_inr numeric(12, 2) NOT NULL
);
CREATE INDEX ON store.order_items (order_id);
CREATE INDEX ON store.order_items (product_id);
COMMENT ON TABLE store.order_items IS 'Products within an order: units sold and line amounts per product';
COMMENT ON COLUMN store.order_items.order_item_id IS 'Primary key';
COMMENT ON COLUMN store.order_items.order_id IS 'Order this line belongs to; references orders';
COMMENT ON COLUMN store.order_items.product_id IS 'Product bought; references products';
COMMENT ON COLUMN store.order_items.quantity IS 'Number of units';
COMMENT ON COLUMN store.order_items.unit_price_inr IS 'Price per unit at the time of the order, in INR';
COMMENT ON COLUMN store.order_items.discount_inr IS 'Total discount on this line in INR';
COMMENT ON COLUMN store.order_items.line_total_inr IS 'quantity * unit_price_inr - discount_inr, in INR';

CREATE TABLE store.refunds (
  refund_id   integer PRIMARY KEY,
  order_id    integer NOT NULL REFERENCES store.orders,
  refunded_at timestamp NOT NULL,
  amount_inr  numeric(12, 2) NOT NULL,
  reason      text NOT NULL CHECK (reason IN ('damaged', 'wrong_item', 'late_delivery', 'changed_mind', 'not_as_described'))
);
CREATE INDEX ON store.refunds (order_id);
COMMENT ON TABLE store.refunds IS 'Money returned to customers for returned orders (refund amount and reason)';
COMMENT ON COLUMN store.refunds.refund_id IS 'Primary key';
COMMENT ON COLUMN store.refunds.order_id IS 'Order refunded; references orders';
COMMENT ON COLUMN store.refunds.refunded_at IS 'When the refund was issued';
COMMENT ON COLUMN store.refunds.amount_inr IS 'Amount refunded in INR';
COMMENT ON COLUMN store.refunds.reason IS 'damaged, wrong_item, late_delivery, changed_mind or not_as_described';

-- ============================ access ============================
-- demo_reader may read these two schemas and nothing else.
GRANT USAGE ON SCHEMA lending, store TO demo_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA lending, store TO demo_reader;
