-- One list for everything with a date to pay: a bill, stock from a supplier, and money that somebody owes the shop.
-- Goods are a cost when they are sold, so a supplier's bill counts for VAT and for the money in the bank, not for the profit.
ALTER TABLE store_expenses
    ADD COLUMN vat smallint NOT NULL DEFAULT 0 CHECK (vat BETWEEN 0 AND 27),
    ADD COLUMN due date,  -- null: an older single cost, paid on the day it started
    ADD COLUMN paid_on date,
    ADD COLUMN incoming boolean NOT NULL DEFAULT false,
    DROP CONSTRAINT store_expenses_category_check,
    ADD CONSTRAINT store_expenses_category_check
        CHECK (category IN ('ads', 'software', 'rent', 'people', 'other', 'goods', 'income')),
    ADD CHECK ((category = 'income') = incoming),
    ADD CHECK (NOT monthly OR (due IS NULL AND paid_on IS NULL AND category NOT IN ('goods', 'income')));

-- What the owner says once: the money in the bank, how the shop pays VAT and income tax.
ALTER TABLE store_numbers ADD COLUMN accounting jsonb;
