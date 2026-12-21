element.addEventListener('click', event => {
    const dock = event.target.closest('.dock')
    if (dock) trigger('opendock', {key:dock.dataset.key})
})
