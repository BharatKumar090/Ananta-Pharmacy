// Small UX animation for admin Contact_Us list rows
(function(){
  document.addEventListener('DOMContentLoaded', function(){
    var rows = document.querySelectorAll('#result_list tbody tr');
    rows.forEach(function(r){
      r.addEventListener('click', function(){
        r.style.transition = 'background-color 260ms ease';
        r.style.backgroundColor = '#fff7d6';
        setTimeout(function(){ r.style.backgroundColor = ''; }, 340);
      });
    });

    // simple entrance animation for filters area
    var filters = document.querySelector('.change-list .filters');
    if(filters) filters.style.animation = 'fadeInUp 420ms ease both';
  });
})();
