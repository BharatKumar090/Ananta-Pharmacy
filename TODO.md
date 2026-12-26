# Task: Remove carts, cart items, customer addresses, and order address snapshot from admin panel and models

## Steps from Approved Plan
1. [x] Backup database: copy db.sqlite3 to db_backup_*.sqlite3 (powershell executed successfully)
2. [ ] Edit anantaapp/models.py: Remove Cart, CartItem, CustomerAddress, OrderAddress classes (and Meta/related)
3. [x] Edit anantaapp/admin.py: Remove import references and admin.site.register calls for these models
4. [ ] Edit anantaapp/views.py: Remove imports, replace address handling with order delivery_address field
5. [ ] Edit anantaapp/extension_views.py: Remove Cart/CustomerAddress functions (session-only cart now)
6. [x] python manage.py makemigrations anantaapp
7. [x] Edit new migration 0037_auto_20260312_1144.py to DeleteModel operations
8. [x] python manage.py migrate anantaapp (successfully applied)
9. [ ] Test cart/checkout/orders still work with session cart, form address input
10. [ ] python manage.py collectstatic
11. [ ] Remove related templates/fields if needed (cart.html checkout.html)
12. [ ] Verify admin panel: no Cart etc models
//my
1 - when i forgot password and write the mail then it will go to the otp page, then after should be show reset password not a change password page.
2 - Notice that every page have need proper validator js validation.
3 - change password and otp page model poupup.