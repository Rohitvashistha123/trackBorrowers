const sidebar = document.querySelector("[data-sidebar]");
const toggle = document.querySelector("[data-nav-toggle]");

if (sidebar && toggle) {
  toggle.addEventListener("click", () => {
    sidebar.classList.toggle("is-open");
  });
}

function filterDependentOptions() {
  document.querySelectorAll("[data-ticket-form]").forEach((form) => {
    const customerSelect = form.querySelector('select[name="customer_id"]');
    const borrowerSelect = form.querySelector('select[name="borrower_id"]');
    const contactSelect = form.querySelector('select[name="waiting_on_contact_id"]');

    if (!customerSelect) {
      return;
    }

    const selectedCustomer = customerSelect.value;
    [borrowerSelect, contactSelect].forEach((select) => {
      if (!select) {
        return;
      }
      Array.from(select.options).forEach((option) => {
        const customerId = option.dataset.customerId;
        if (!customerId) {
          option.hidden = false;
          return;
        }
        const visible = !selectedCustomer || customerId === selectedCustomer;
        option.hidden = !visible;
        if (!visible && option.selected) {
          option.selected = false;
        }
      });
    });
  });
}

filterDependentOptions();
document.addEventListener("change", (event) => {
  if (event.target && event.target.matches('select[name="customer_id"]')) {
    filterDependentOptions();
  }
});

