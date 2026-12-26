(function () {
  function getCategoryId() {
    var catField = document.getElementById("id_cat_id");
    if (!catField) return null;
    return catField.value || null;
  }

  function clearOptions(selectEl) {
    while (selectEl.options.length > 0) {
      selectEl.remove(0);
    }
  }

  function setOptions(selectEl, items, keepPlaceholder) {
    clearOptions(selectEl);
    if (keepPlaceholder) {
      var emptyOption = document.createElement("option");
      emptyOption.value = "";
      emptyOption.text = "---------";
      selectEl.appendChild(emptyOption);
    }
    items.forEach(function (item) {
      var opt = document.createElement("option");
      opt.value = item.id;
      opt.text = item.text;
      if (item.cat) {
        opt.setAttribute("data-cat", item.cat);
      }
      selectEl.appendChild(opt);
    });
  }

  function buildLookupUrl() {
    return "/admin/anantaapp/product/subcategories/";
  }

  function fetchSubcategories(categoryId, selectedId) {
    var subcatField = document.getElementById("id_subcat_id");
    if (!subcatField) return;
    if (!categoryId) {
      return;
    }
    var url = buildLookupUrl() + "?category_id=" + encodeURIComponent(categoryId);
    fetch(url, { credentials: "same-origin" })
      .then(function (res) { return res.json(); })
      .then(function (data) {
        var items = data.results || [];
        setOptions(subcatField, items, true);
        if (selectedId) {
          subcatField.value = selectedId;
        }
        if (window.django && window.django.jQuery) {
          window.django.jQuery(subcatField).trigger("change");
        }
      })
      .catch(function () {
        // keep existing options if request fails
      });
  }

  function captureAllOptions() {
    var items = [];
    for (var i = 0; i < subcatField.options.length; i++) {
      var opt = subcatField.options[i];
      if (!opt.value) continue;
      var cat = opt.getAttribute("data-cat") || (opt.dataset ? opt.dataset.cat : null);
      items.push({ id: opt.value, text: opt.text, cat: cat });
    }
    return items;
  }

  document.addEventListener("DOMContentLoaded", function () {
    var catField = document.getElementById("id_cat_id");
    var subcatField = document.getElementById("id_subcat_id");
    if (!catField || !subcatField) return;
    if (catField.dataset.subcatFilterBound === "1") return;
    catField.dataset.subcatFilterBound = "1";

    var allOptions = captureAllOptions();
    var currentSubcat = subcatField.value;
    var currentCategory = getCategoryId();
    if (currentCategory) {
      var filtered = allOptions.filter(function (item) { return item.cat === currentCategory; });
      if (filtered.length) {
        setOptions(subcatField, filtered, true);
        if (currentSubcat) subcatField.value = currentSubcat;
        if (window.django && window.django.jQuery) {
          window.django.jQuery(subcatField).trigger("change");
        }
      } else {
        fetchSubcategories(currentCategory, currentSubcat);
      }
    }

    function onCategoryChange() {
      var categoryId = getCategoryId();
      if (!categoryId) {
        setOptions(subcatField, [], true);
        return;
      }
      var filtered = allOptions.filter(function (item) { return item.cat === categoryId; });
      if (filtered.length) {
        setOptions(subcatField, filtered, true);
        if (window.django && window.django.jQuery) {
          window.django.jQuery(subcatField).trigger("change");
        }
        return;
      }
      fetchSubcategories(categoryId, null);
    }

    if (window.django && window.django.jQuery) {
      window.django.jQuery(catField).on("change", onCategoryChange);
    } else {
      catField.addEventListener("change", onCategoryChange);
    }
  });
})();
