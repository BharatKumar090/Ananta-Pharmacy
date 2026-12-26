(function () {
    "use strict";

    var searchForms = document.querySelectorAll(".ananta-search");
    if (!searchForms.length) {
        return;
    }

    function debounce(fn, wait) {
        var timer;
        return function () {
            var context = this;
            var args = arguments;
            clearTimeout(timer);
            timer = setTimeout(function () {
                fn.apply(context, args);
            }, wait);
        };
    }

    function closeDropdown(dropdown) {
        dropdown.classList.remove("is-open");
        dropdown.innerHTML = "";
        dropdown.setAttribute("aria-hidden", "true");
    }

    function createResultItem(item, index) {
        function esc(value) {
            return String(value || "")
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;")
                .replace(/"/g, "&quot;")
                .replace(/'/g, "&#39;");
        }

        var thumb = item.image ? item.image : "/static/img/product/placeholder.png";
        var category = item.category || "Category";
        var subcategory = item.subcategory || "";
        var subText = [category, subcategory, "SKU: " + item.sku].filter(Boolean).join(" | ");

        return (
            '<li class="ananta-search-row">' +
                '<a class="ananta-search-item" href="' + esc(item.url) + '" data-url="' + esc(item.url) + '" data-index="' + index + '">' +
                    '<img class="ananta-search-thumb" src="' + esc(thumb) + '" alt="' + esc(item.name) + '">' +
                    '<span class="ananta-search-meta">' +
                        '<span class="ananta-search-title">' + esc(item.name) + "</span>" +
                        '<span class="ananta-search-sub">' + esc(subText) + "</span>" +
                    "</span>" +
                "</a>" +
            "</li>"
        );
    }

    function bindLiveSearch(form) {
        var input = form.querySelector('input[name="q"]');
        if (!input) {
            return;
        }

        var dropdown = document.createElement("div");
        dropdown.className = "ananta-search-live";
        dropdown.setAttribute("aria-hidden", "true");
        form.appendChild(dropdown);

        var activeIndex = -1;
        var currentItems = [];

        function setActive(index) {
            var itemNodes = dropdown.querySelectorAll(".ananta-search-item");
            itemNodes.forEach(function (node) {
                node.classList.remove("active");
            });
            if (index >= 0 && itemNodes[index]) {
                itemNodes[index].classList.add("active");
                activeIndex = index;
            } else {
                activeIndex = -1;
            }
        }

        function renderResults(query, results) {
            currentItems = results || [];
            activeIndex = -1;

            if (!currentItems.length) {
                dropdown.innerHTML = '<div class="ananta-search-empty">No products found.</div>';
                dropdown.classList.add("is-open");
                dropdown.setAttribute("aria-hidden", "false");
                return;
            }

            var html = '<ul class="ananta-search-list">' + currentItems.map(createResultItem).join("") + "</ul>";
            html += '<a class="ananta-search-all" href="/product/?q=' + encodeURIComponent(query) + '">View all results</a>';
            dropdown.innerHTML = html;
            dropdown.classList.add("is-open");
            dropdown.setAttribute("aria-hidden", "false");
        }

        var fetchResults = debounce(function () {
            var query = input.value.trim();
            if (query.length < 1) {
                closeDropdown(dropdown);
                return;
            }

            fetch("/live-search/?q=" + encodeURIComponent(query), {
                method: "GET",
                headers: { "X-Requested-With": "XMLHttpRequest" }
            })
                .then(function (response) {
                    if (!response.ok) {
                        throw new Error("Search request failed.");
                    }
                    return response.json();
                })
                .then(function (data) {
                    renderResults(query, data.results || []);
                })
                .catch(function () {
                    closeDropdown(dropdown);
                });
        }, 220);

        input.addEventListener("input", fetchResults);

        input.addEventListener("focus", function () {
            if (input.value.trim().length > 0 && dropdown.innerHTML.trim() !== "") {
                dropdown.classList.add("is-open");
                dropdown.setAttribute("aria-hidden", "false");
            }
        });

        input.addEventListener("keydown", function (event) {
            var items = dropdown.querySelectorAll(".ananta-search-item");
            if (!items.length || !dropdown.classList.contains("is-open")) {
                return;
            }

            if (event.key === "ArrowDown") {
                event.preventDefault();
                setActive(Math.min(activeIndex + 1, items.length - 1));
            } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActive(Math.max(activeIndex - 1, 0));
            } else if (event.key === "Enter" && activeIndex >= 0) {
                event.preventDefault();
                window.location.href = items[activeIndex].getAttribute("data-url");
            } else if (event.key === "Escape") {
                closeDropdown(dropdown);
            }
        });

        dropdown.addEventListener("click", function (event) {
            var target = event.target.closest(".ananta-search-item");
            if (!target) {
                return;
            }
            event.preventDefault();
            window.location.href = target.getAttribute("data-url");
        });

        document.addEventListener("click", function (event) {
            if (!form.contains(event.target)) {
                closeDropdown(dropdown);
            }
        });
    }

    searchForms.forEach(bindLiveSearch);
})();

(function () {
    "use strict";

    var overlay = document.getElementById("anantaAuthOverlay");
    if (!overlay) {
        return;
    }

    var isLoggedIn = overlay.getAttribute("data-is-logged-in") === "1";
    var pageName = overlay.getAttribute("data-page-name") || "";
    var blockedPages = ["login", "register", "forgotpassword", "change_password", "reset_password"];
    var loginModal = document.getElementById("anantaLoginModal");
    var registerModal = document.getElementById("anantaRegisterModal");
    var alertModal = document.getElementById("anantaAuthAlertModal");
    var loginForm = document.getElementById("anantaLoginForm");
    var registerForm = document.getElementById("anantaRegisterForm");
    var firstLoginInput = document.getElementById("ananta-login-identifier");
    var firstRegisterInput = document.getElementById("ananta-reg-full-name");

    function getCookie(name) {
        var cookieValue = null;
        if (document.cookie && document.cookie !== "") {
            var cookies = document.cookie.split(";");
            for (var i = 0; i < cookies.length; i += 1) {
                var cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + "=")) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }

    function showOverlay() {
        overlay.classList.add("is-open");
        overlay.setAttribute("aria-hidden", "false");
        document.body.classList.add("ananta-modal-open");
    }

    function hideOverlay() {
        overlay.classList.remove("is-open");
        overlay.setAttribute("aria-hidden", "true");
        document.body.classList.remove("ananta-modal-open");
    }

    function activateModal(targetModal) {
        [loginModal, registerModal, alertModal].forEach(function (modal) {
            if (modal) modal.classList.remove("is-active");
        });
        if (targetModal) targetModal.classList.add("is-active");
    }

    function openLoginModal() {
        clearFieldErrors(loginForm);
        activateModal(loginModal);
        showOverlay();
        setTimeout(function () {
            if (firstLoginInput) firstLoginInput.focus();
        }, 80);
    }

    function openRegisterModal() {
        clearFieldErrors(registerForm);
        activateModal(registerModal);
        showOverlay();
        setTimeout(function () {
            if (firstRegisterInput) firstRegisterInput.focus();
        }, 80);
    }

    function closeAuth() {
        hideOverlay();
        localStorage.setItem("ananta_auth_prompt_seen", "1");
    }

    function clearFieldErrors(form) {
        if (!form) return;
        form.querySelectorAll("input").forEach(function (input) {
            input.classList.remove("is-invalid");
        });
        form.querySelectorAll(".ananta-field-error").forEach(function (errorNode) {
            errorNode.textContent = "";
        });
    }

    function showFieldError(form, fieldName, message) {
        if (!form) return;
        var field = form.querySelector('[name="' + fieldName + '"]');
        var errorNode = form.querySelector('[data-error-for="' + fieldName + '"]');
        if (field) field.classList.add("is-invalid");
        if (errorNode) errorNode.textContent = message || "";
    }

    function setButtonLoading(button, loading) {
        if (!button) return;
        if (loading) {
            button.dataset.originalText = button.textContent;
            button.textContent = button.getAttribute("data-loading-text") || "Please wait...";
            button.disabled = true;
        } else {
            button.textContent = button.dataset.originalText || button.textContent;
            button.disabled = false;
        }
    }

    function showAlertPopup(title, message, buttons, isError) {
        if (!alertModal) return;
        var titleNode = alertModal.querySelector(".ananta-alert-title");
        var messageNode = alertModal.querySelector(".ananta-alert-message");
        var actionsNode = alertModal.querySelector(".ananta-alert-actions");

        if (titleNode) titleNode.textContent = title || "Notice";
        if (messageNode) messageNode.textContent = message || "";
        if (actionsNode) {
            actionsNode.innerHTML = "";
            (buttons || []).forEach(function (btn) {
                var node = document.createElement("button");
                node.type = "button";
                node.className = "ananta-auth-btn " + (btn.className || "ananta-auth-btn-primary");
                node.textContent = btn.label || "OK";
                node.addEventListener("click", function () {
                    if (typeof btn.onClick === "function") btn.onClick();
                });
                actionsNode.appendChild(node);
            });
        }

        alertModal.classList.toggle("ananta-auth-alert-error", !!isError);
        alertModal.classList.toggle("ananta-auth-alert-success", !isError);

        activateModal(alertModal);
        showOverlay();
    }

    function validateRegisterClient(formData) {
        var errors = {};
        var fullName = (formData.get("full_name") || "").toString().trim();
        var email = (formData.get("email") || "").toString().trim();
        var mobile = (formData.get("mobile") || "").toString().trim();
        var password = (formData.get("password") || "").toString();
        var confirmPassword = (formData.get("confirm_password") || "").toString();

        if (!fullName) errors.full_name = "Full Name cannot be empty.";

        if (!email) {
            errors.email = "Email is required.";
        } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            errors.email = "Email format is invalid.";
        }

        if (!mobile) {
            errors.mobile = "Mobile number is required.";
        } else if (!/^\d{10}$/.test(mobile)) {
            errors.mobile = "Mobile number must be exactly 10 digits.";
        }

        if (!password) {
            errors.password = "Password is required.";
        } else if (password.length < 8) {
            errors.password = "Password must be at least 8 characters.";
        } else if (!/[A-Z]/.test(password)) {
            errors.password = "Password must include one uppercase letter.";
        } else if (!/\d/.test(password)) {
            errors.password = "Password must include one number.";
        }

        if (!confirmPassword) {
            errors.confirm_password = "Confirm Password is required.";
        } else if (confirmPassword !== password) {
            errors.confirm_password = "Confirm Password must match Password.";
        }

        return errors;
    }

    overlay.querySelectorAll("[data-auth-close]").forEach(function (btn) {
        btn.addEventListener("click", closeAuth);
    });
    overlay.querySelectorAll("[data-open-register]").forEach(function (btn) {
        btn.addEventListener("click", openRegisterModal);
    });
    overlay.querySelectorAll("[data-open-login]").forEach(function (btn) {
        btn.addEventListener("click", openLoginModal);
    });

    document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && overlay.classList.contains("is-open")) {
            closeAuth();
        }
    });

    if (loginForm) {
        loginForm.addEventListener("submit", function (event) {
            event.preventDefault();
            clearFieldErrors(loginForm);
            var submitBtn = loginForm.querySelector('button[type="submit"]');
            var formData = new FormData(loginForm);
            var identifier = (formData.get("identifier") || "").toString().trim();
            var password = (formData.get("password") || "").toString().trim();

            if (!identifier) showFieldError(loginForm, "identifier", "Email or Mobile is required.");
            if (!password) showFieldError(loginForm, "password", "Password is required.");
            if (!identifier || !password) return;

            setButtonLoading(submitBtn, true);
            fetch("/auth/modal-login/", {
                method: "POST",
                headers: {
                    "X-CSRFToken": getCookie("csrftoken"),
                    "X-Requested-With": "XMLHttpRequest"
                },
                body: formData
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        if (!response.ok) throw data;
                        return data;
                    });
                })
                .then(function (data) {
                    localStorage.setItem("ananta_auth_prompt_seen", "1");
                    showAlertPopup("Login Successful", data.message || "Welcome back!", [
                        {
                            label: "Continue",
                            className: "ananta-auth-btn-primary",
                            onClick: function () {
                                window.location.href = data.redirect_url || "/";
                            }
                        }
                    ], false);
                })
                .catch(function (err) {
                    var fieldErrors = err.field_errors || {};
                    Object.keys(fieldErrors).forEach(function (key) {
                        showFieldError(loginForm, key, fieldErrors[key]);
                    });

                    if (err.code === "user_not_found") {
                        showAlertPopup(
                            "User Not Found",
                            err.message || "User not found. Please register first.",
                            [
                                { label: "Register Here", className: "ananta-auth-btn-primary", onClick: openRegisterModal },
                                { label: "Close", className: "ananta-auth-btn-secondary", onClick: closeAuth }
                            ],
                            true
                        );
                    } else if (err.message && !Object.keys(fieldErrors).length) {
                        showAlertPopup("Login Failed", err.message, [{ label: "Try Again", className: "ananta-auth-btn-primary", onClick: openLoginModal }], true);
                    }
                })
                .finally(function () {
                    setButtonLoading(submitBtn, false);
                });
        });
    }

    if (registerForm) {
        registerForm.addEventListener("submit", function (event) {
            event.preventDefault();
            clearFieldErrors(registerForm);
            var submitBtn = registerForm.querySelector('button[type="submit"]');
            var formData = new FormData(registerForm);
            var clientErrors = validateRegisterClient(formData);

            if (Object.keys(clientErrors).length) {
                Object.keys(clientErrors).forEach(function (key) {
                    showFieldError(registerForm, key, clientErrors[key]);
                });
                return;
            }

            setButtonLoading(submitBtn, true);
            fetch("/auth/modal-register/", {
                method: "POST",
                headers: {
                    "X-CSRFToken": getCookie("csrftoken"),
                    "X-Requested-With": "XMLHttpRequest"
                },
                body: formData
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        if (!response.ok) throw data;
                        return data;
                    });
                })
                .then(function (data) {
                    registerForm.reset();
                    showAlertPopup(
                        "Success",
                        data.message || "Registration Successfully Done!",
                        [{ label: "Go to Login", className: "ananta-auth-btn-primary", onClick: openLoginModal }],
                        false
                    );
                })
                .catch(function (err) {
                    var fieldErrors = err.field_errors || {};
                    if (Object.keys(fieldErrors).length) {
                        Object.keys(fieldErrors).forEach(function (key) {
                            showFieldError(registerForm, key, fieldErrors[key]);
                        });
                    } else {
                        showAlertPopup("Registration Failed", err.message || "Please try again.", [{ label: "Try Again", className: "ananta-auth-btn-primary", onClick: openRegisterModal }], true);
                    }
                })
                .finally(function () {
                    setButtonLoading(submitBtn, false);
                });
        });
    }

    if (!isLoggedIn && blockedPages.indexOf(pageName) === -1) {
        var seen = localStorage.getItem("ananta_auth_prompt_seen");
        if (!seen) {
            setTimeout(openLoginModal, 450);
        }
    }
})();

(function () {
    "use strict";

    var root = document.documentElement;
    var themeToggles = document.querySelectorAll("[data-theme-toggle]");
    var desktopLang = document.getElementById("anantaLanguageSelect");
    var mobileLang = document.getElementById("anantaLanguageSelectMobile");

    function applyTheme(theme) {
        var safeTheme = theme === "dark" ? "dark" : "light";
        root.setAttribute("data-theme", safeTheme);
        try {
            localStorage.setItem("ananta_theme", safeTheme);
        } catch (e) {}

        themeToggles.forEach(function (btn) {
            var icon = btn.querySelector("i");
            if (!icon) return;
            icon.className = safeTheme === "dark" ? "fas fa-sun" : "fas fa-moon";
        });
    }

    var translations = {
        en: {
            search_here: "Search here...",
            account: "Account",
            logout: "Logout",
            admin_panel: "Admin Panel",
            login: "Login",
            customer_login: "Customer Login",
            delivery_login: "Delivery Person Login",
            wish_list: "Wish List",
            categories: "Categories",
            all_products: "All Products",
            home: "Home",
            about: "About",
            shop: "Shop",
            prescription: "Prescription",
            news: "News",
            contact: "Contact",
            language: "Language",
            my_account: "My Account"
        },
        hi: {
            search_here: "यहां खोजें...",
            account: "खाता",
            logout: "लॉगआउट",
            admin_panel: "एडमिन पैनल",
            login: "लॉगिन",
            customer_login: "कस्टमर लॉगिन",
            delivery_login: "डिलिवरी लॉगिन",
            wish_list: "विश लिस्ट",
            categories: "श्रेणियां",
            all_products: "सभी उत्पाद",
            home: "होम",
            about: "हमारे बारे में",
            shop: "शॉप",
            prescription: "प्रिस्क्रिप्शन",
            news: "समाचार",
            contact: "संपर्क",
            language: "भाषा",
            my_account: "मेरा खाता"
        },
        gu: {
            search_here: "અહીં શોધો...",
            account: "એકાઉન્ટ",
            logout: "લૉગઆઉટ",
            admin_panel: "એડમિન પેનલ",
            login: "લૉગિન",
            customer_login: "કસ્ટમર લૉગિન",
            delivery_login: "ડિલિવરી લૉગિન",
            wish_list: "વિશ લિસ્ટ",
            categories: "કેટેગરીઝ",
            all_products: "બધા પ્રોડક્ટ્સ",
            home: "હોમ",
            about: "અમારા વિશે",
            shop: "શોપ",
            prescription: "પ્રિસ્ક્રિપ્શન",
            news: "ન્યૂઝ",
            contact: "સંપર્ક",
            language: "ભાષા",
            my_account: "મારું એકાઉન્ટ"
        }
    };

    function applyLanguage(lang) {
        var safeLang = translations[lang] ? lang : "en";
        var dict = translations[safeLang];

        document.querySelectorAll("[data-i18n]").forEach(function (node) {
            var key = node.getAttribute("data-i18n");
            if (dict[key]) {
                node.textContent = dict[key];
            }
        });

        document.querySelectorAll("[data-i18n-placeholder]").forEach(function (node) {
            var key = node.getAttribute("data-i18n-placeholder");
            if (dict[key]) {
                node.setAttribute("placeholder", dict[key]);
            }
        });

        if (desktopLang) desktopLang.value = safeLang;
        if (mobileLang) mobileLang.value = safeLang;

        try {
            localStorage.setItem("ananta_lang", safeLang);
        } catch (e) {}
    }

    themeToggles.forEach(function (btn) {
        btn.addEventListener("click", function () {
            var current = root.getAttribute("data-theme") === "dark" ? "dark" : "light";
            applyTheme(current === "dark" ? "light" : "dark");
        });
    });

    if (desktopLang) {
        desktopLang.addEventListener("change", function () {
            applyLanguage(desktopLang.value);
        });
    }

    if (mobileLang) {
        mobileLang.addEventListener("change", function () {
            applyLanguage(mobileLang.value);
        });
    }

    var savedTheme = "light";
    var savedLang = "en";
    try {
        savedTheme = localStorage.getItem("ananta_theme") || "light";
        savedLang = localStorage.getItem("ananta_lang") || "en";
    } catch (e) {}

    applyTheme(savedTheme);
    applyLanguage(savedLang);
})();

(function () {
    "use strict";

    var dropdown = document.querySelector(".ananta-category-dropdown");
    if (!dropdown) {
        return;
    }

    var toggle = dropdown.querySelector("#anantaCategoryToggle");
    var menu = dropdown.querySelector("#anantaCategoryMenu");
    var submenuParents = dropdown.querySelectorAll(".ananta-category-menu > li.has-submenu");

    if (!toggle || !menu) {
        return;
    }

    function setExpanded(isOpen) {
        dropdown.classList.toggle("is-open", !!isOpen);
        toggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
    }

    function closeAllSubmenus() {
        submenuParents.forEach(function (item) {
            item.classList.remove("is-open");
        });
    }

    function closeAllMenus() {
        setExpanded(false);
        closeAllSubmenus();
    }

    toggle.addEventListener("click", function (event) {
        event.preventDefault();
        var isOpen = dropdown.classList.contains("is-open");
        if (isOpen) {
            closeAllMenus();
        } else {
            setExpanded(true);
        }
    });

    submenuParents.forEach(function (item) {
        var parentLink = item.querySelector(":scope > a");
        if (!parentLink) {
            return;
        }

        parentLink.addEventListener("click", function (event) {
            if (window.innerWidth < 992) {
                return;
            }

            if (!dropdown.classList.contains("is-open")) {
                return;
            }

            if (!item.classList.contains("is-open")) {
                event.preventDefault();
                closeAllSubmenus();
                item.classList.add("is-open");
            }
        });

        item.addEventListener("mouseenter", function () {
            if (window.innerWidth < 992) {
                return;
            }
            if (!dropdown.classList.contains("is-open")) {
                return;
            }
            closeAllSubmenus();
            item.classList.add("is-open");
        });
    });

    document.addEventListener("click", function (event) {
        if (!dropdown.contains(event.target)) {
            closeAllMenus();
        }
    });

    dropdown.addEventListener("keydown", function (event) {
        if (event.key === "Escape") {
            closeAllMenus();
            toggle.focus();
        }
    });
})();

(function () {
    "use strict";

    function ensureValidationStyles() {
        if (document.getElementById("ananta-js-validator-style")) {
            return;
        }
        var style = document.createElement("style");
        style.id = "ananta-js-validator-style";
        style.textContent =
            ".js-validator-error{display:block;margin-top:6px;color:#c62828;font-size:12px;font-weight:600;line-height:1.3;}" +
            ".js-invalid-field{border-color:#d64545 !important;box-shadow:0 0 0 2px rgba(214,69,69,0.12) !important;}";
        document.head.appendChild(style);
    }

    function isEmptyField(field) {
        if (field.type === "checkbox" || field.type === "radio") {
            if (!field.name) {
                return !field.checked;
            }
            var checked = field.form.querySelector('input[name="' + field.name.replace(/"/g, '\\"') + '"]:checked');
            return !checked;
        }
        if (field.type === "file") {
            return !field.files || !field.files.length;
        }
        if (field.tagName === "SELECT") {
            return !String(field.value || "").trim();
        }
        return !String(field.value || "").trim();
    }

    function clearFieldError(field) {
        if (!field) return;
        field.classList.remove("js-invalid-field");
        field.removeAttribute("aria-invalid");
        var holder = field.closest(".rx-field, .form-group, .field, .input-group, .col-md-6, .col-md-12, .col-sm-6, .col-sm-12") || field.parentElement;
        if (!holder) return;
        var customErr = holder.querySelector(".js-validator-error");
        if (customErr) {
            customErr.remove();
        }
    }

    function showFieldError(field, message) {
        if (!field) return;
        clearFieldError(field);
        field.classList.add("js-invalid-field");
        field.setAttribute("aria-invalid", "true");

        var holder = field.closest(".rx-field, .form-group, .field, .input-group, .col-md-6, .col-md-12, .col-sm-6, .col-sm-12") || field.parentElement;
        if (!holder) return;

        var err = document.createElement("small");
        err.className = "js-validator-error";
        err.textContent = message;
        holder.appendChild(err);
    }

    function getFieldMessage(field) {
        var value = String(field.value || "").trim();

        if (field.hasAttribute("required") && isEmptyField(field)) {
            return field.type === "file" ? "Please select a file." : "This field is required.";
        }

        if (!value) {
            return "";
        }

        if (field.type === "email") {
            var emailOk = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);
            if (!emailOk) return "Please enter a valid email address.";
        }

        if (field.getAttribute("minlength")) {
            var minLen = parseInt(field.getAttribute("minlength"), 10);
            if (Number.isFinite(minLen) && value.length < minLen) {
                return "Minimum " + minLen + " characters required.";
            }
        }

        if (field.getAttribute("maxlength")) {
            var maxLen = parseInt(field.getAttribute("maxlength"), 10);
            if (Number.isFinite(maxLen) && value.length > maxLen) {
                return "Maximum " + maxLen + " characters allowed.";
            }
        }

        if (field.getAttribute("pattern")) {
            try {
                var pattern = field.getAttribute("pattern");
                var patternRegex = new RegExp("^(?:" + pattern + ")$");
                if (!patternRegex.test(value)) {
                    return "Please enter a valid value.";
                }
            } catch (e) {}
        }

        if (field.type === "file" && field.files && field.files.length && field.getAttribute("accept")) {
            var accepts = field.getAttribute("accept").split(",").map(function (x) { return x.trim().toLowerCase(); }).filter(Boolean);
            var file = field.files[0];
            var fileName = (file.name || "").toLowerCase();
            var mime = (file.type || "").toLowerCase();
            var ok = accepts.some(function (rule) {
                if (!rule) return false;
                if (rule.charAt(0) === ".") return fileName.endsWith(rule);
                if (rule.endsWith("/*")) return mime.indexOf(rule.slice(0, -1)) === 0;
                return mime === rule;
            });
            if (!ok) return "Selected file type is not allowed.";
        }

        return "";
    }

    function validateForm(form) {
        var fields = form.querySelectorAll("input, textarea, select");
        var firstInvalid = null;

        fields.forEach(function (field) {
            if (field.disabled) return;
            if (field.type === "hidden" || field.type === "submit" || field.type === "button" || field.type === "reset") return;
            clearFieldError(field);
            var message = getFieldMessage(field);
            if (message) {
                showFieldError(field, message);
                if (!firstInvalid) firstInvalid = field;
            }
        });

        if (firstInvalid) {
            try {
                firstInvalid.focus({ preventScroll: false });
            } catch (e) {
                firstInvalid.focus();
            }
            return false;
        }
        return true;
    }

    function shouldAttachValidator(form) {
        if (!form || form.hasAttribute("novalidate")) return false;
        return !!form.querySelector("[required], [pattern], [minlength], [maxlength], input[type='email'], input[type='file'][accept]");
    }

    document.addEventListener("DOMContentLoaded", function () {
        ensureValidationStyles();

        var forms = document.querySelectorAll("form");
        forms.forEach(function (form) {
            if (!shouldAttachValidator(form)) return;

            form.setAttribute("novalidate", "novalidate");

            form.addEventListener("submit", function (event) {
                if (!validateForm(form)) {
                    event.preventDefault();
                    event.stopPropagation();
                }
            });

            form.querySelectorAll("input, textarea, select").forEach(function (field) {
                field.addEventListener("input", function () {
                    clearFieldError(field);
                });
                field.addEventListener("change", function () {
                    clearFieldError(field);
                });
            });
        });
    });
})();

(function () {
    "use strict";

    document.addEventListener("contextmenu", function (event) {
        event.preventDefault();
    });
})();
