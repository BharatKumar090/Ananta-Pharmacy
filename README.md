<div align="center">

# Ananta Pharmacy

### Online pharmacy and medicine ordering platform built with Django

Browse medicines and healthcare products, upload prescriptions, place orders, pay online, track delivery, and manage pharmacy operations from dedicated admin and delivery panels.

[![Django](https://img.shields.io/badge/Django-4.2-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Razorpay](https://img.shields.io/badge/Razorpay-Payments-0C2451?style=for-the-badge&logo=razorpay&logoColor=white)](https://razorpay.com/)
[![Render](https://img.shields.io/badge/Render-Deployment-46E3B7?style=for-the-badge&logo=render&logoColor=black)](https://render.com/)

</div>

## Overview

Ananta Pharmacy is a full-stack pharmacy e-commerce application developed as a student project. It supports the complete customer journey from product discovery and prescription upload to checkout, online payment, order tracking, returns and notifications.

The project also includes operational tools for pharmacy administrators and delivery staff, including catalogue management, order handling, stock and expiry reports, sales reports and delivery status updates.

## Features

### Customer experience

- Browse products by category and subcategory
- Live product search and detailed product pages
- Offers, wishlist and session-based cart
- Checkout with delivery address
- Razorpay online payment integration
- Order confirmation, invoice and payment receipt
- Order tracking, cancellation and return requests
- Prescription upload and prescription history
- Account, address, notification and security pages
- Product feedback and contact support
- Email OTP for account verification and password recovery

### Pharmacy administration

- Custom admin dashboard and analytics
- Product, category and offer management
- Order creation, review and status updates
- Sales, order, stock, user and product reports
- Product expiry and expired-product reporting
- Low-stock alerts
- Report export support
- Customer feedback, prescriptions and notifications management

### Delivery operations

- Separate delivery staff login and dashboard
- Pickup and out-for-delivery order queues
- Live order status updates
- Delivery history and staff profile management
- Password change and OTP verification flows

## Technology stack

| Area | Technology |
| --- | --- |
| Backend | Python, Django 4.2 |
| Frontend | Django templates, HTML, CSS, JavaScript |
| Database | PostgreSQL in production, SQLite for local development |
| Payments | Razorpay |
| Admin UI | Django Admin, Jazzmin |
| Static files | WhiteNoise |
| Images | Pillow |
| Server | Gunicorn |
| Deployment | Render |

## Project structure

```text
Ananta-Pharmacy/
├── Ananta/                 # Django project settings and root URLs
├── anantaapp/              # Storefront, products, orders, payments and admin tools
│   ├── fixtures/           # Catalogue seed data
│   ├── management/         # Catalogue and maintenance commands
│   ├── migrations/
│   ├── models.py
│   ├── urls.py
│   └── views.py
├── delivery_panel/         # Delivery staff dashboard and order workflow
├── templates/              # Customer, admin and delivery templates
├── static/                 # CSS, JavaScript, fonts and images
├── media/                  # Product and category images
├── render.yaml             # Render web service and database blueprint
├── requirements.txt
├── .env.example            # Safe environment-variable template
└── manage.py
```

## Getting started

### Prerequisites

- Python 3.12
- pip
- Git

### Local setup

```bash
git clone https://github.com/BharatKumar090/Ananta-Pharmacy.git
cd Ananta-Pharmacy

python -m venv .venv
```

Activate the virtual environment:

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

```bash
# macOS or Linux
source .venv/bin/activate
```

Install dependencies and configure the environment:

```bash
pip install -r requirements.txt
cp .env.example .env
```

On Windows, copy `.env.example` to `.env` manually if `cp` is unavailable. Update `.env` with your own local values. Never commit the real `.env` file.

Run migrations and start the development server:

```bash
python manage.py migrate
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

To create an administrator account:

```bash
python manage.py createsuperuser
```

## Environment variables

Use `.env.example` as the template. Important variables include:

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Django secret key |
| `DJANGO_DEBUG` | Enable debug mode locally only |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed hosts |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Trusted origins for CSRF protection |
| `DATABASE_URL` | PostgreSQL connection string in production |
| `EMAIL_HOST_USER` | Sending email account |
| `EMAIL_HOST_PASSWORD` | Email app password or provider credential |
| `RAZORPAY_KEY_ID` | Razorpay public key ID |
| `RAZORPAY_KEY_SECRET` | Razorpay secret key |

Real secrets must stay in local `.env` files or the deployment platform's environment settings. They must never be committed to GitHub.

## Deployment

The repository includes a `render.yaml` blueprint for deploying the Django web service and PostgreSQL database on Render. The build installs dependencies, collects static files, runs migrations and seeds the product catalogue. Gunicorn serves the application in production.

Before a production deployment, configure the email and Razorpay environment variables in Render and confirm that the catalogue seed data is valid UTF-8.

## Security notes

- Debug mode is controlled by environment variables.
- Production settings enable HTTPS redirect, secure cookies and HSTS.
- Secrets are loaded from environment variables.
- Uploaded sensitive media and local databases are excluded through `.gitignore`.
- Payment verification is handled through Razorpay's server-side verification flow.

## Author

**Bharat Sodha** — MCA student and aspiring full-stack developer.

- GitHub: [BharatKumar090](https://github.com/BharatKumar090)
- LinkedIn: [Bharat Sodha](https://www.linkedin.com/in/bharat-sodha)

## Project status

Ananta Pharmacy is an actively developed student project. Features, catalogue data and deployment configuration may continue to change as the project improves.
