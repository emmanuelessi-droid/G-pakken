document.addEventListener('DOMContentLoaded', function(){
  var tables=document.querySelectorAll('table.datatable');
  if(!tables.length) return;
  tables.forEach(function(t){
    if(t.id && document.querySelector('[data-search-target="#'+t.id+'"]')) return;
    var buttons=[{extend:'copy',text:'<i class="fas fa-copy"></i> Copier',className:'dt-btn'},{extend:'csv',text:'<i class="fas fa-file-csv"></i> CSV',className:'dt-btn'},{extend:'excel',text:'<i class="fas fa-file-excel"></i> Excel',className:'dt-btn'},{extend:'pdf',text:'<i class="fas fa-file-pdf"></i> PDF',className:'dt-btn'},{extend:'print',text:'<i class="fas fa-print"></i> Imprimer',className:'dt-btn'}];
    var hasActions=false;
    t.querySelectorAll('thead th').forEach(function(th){if(th.textContent.trim().toLowerCase()==='actions'){hasActions=true}});
    var colDef=[];
    if(hasActions){colDef.push({targets:'_all',orderable:false})}
    var frLang={
      sEmptyTable:'Aucune donnee disponible dans le tableau',
      sInfo:'Affichage de _START_ a _END_ sur _TOTAL_ entree(s)',
      sInfoEmpty:'Affichage de 0 a 0 sur 0 entree',
      sInfoFiltered:'(filtre de _MAX_ entree(s) au total)',
      sInfoThousands:' ',
      sLengthMenu:'Afficher _MENU_ entrees',
      sLoadingRecords:'Chargement en cours...',
      sProcessing:'Traitement en cours...',
      sSearch:'Rechercher :',
      sZeroRecords:'Aucun enregistrement correspondant trouve',
      oAria:{sSortAscending:': activer le tri par ordre croissant',sSortDescending:': activer le tri par ordre decroissant'},
      oPaginate:{sFirst:'Premier',sLast:'Dernier',sNext:'Suivant',sPrevious:'Precedent'}
    };
    window.datatable_lang = frLang;
    try{new DataTable(t,{language:frLang,pageLength:25,lengthMenu:[[10,25,50,-1],[10,25,50,'Tout']],layout:{topStart:'buttons',topEnd:'search',bottomStart:'info',bottomEnd:'paging'},buttons:buttons,columnDefs:colDef})}catch(e){}
  });
});
