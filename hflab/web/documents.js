element.addEventListener('click', event => {
    const button = event.target.closest('button')
    if (!button) return
    if (button.dataset.jump) {
        const target = document.getElementById(button.dataset.jump)
        target?.scrollIntoView({block:'center'})
        target?.querySelector('textarea,input:not([type=file])')?.focus({preventScroll:true})
    }
    if (button.hasAttribute('data-source') && button.getAttribute('aria-pressed') !== 'true')
        trigger('sourcepick', {doc:button.dataset.source})
})
element.addEventListener('input', event => {
    if (!event.target.matches('input[type=search]')) return
    const text = event.target.value.toLocaleLowerCase('ro').trim()
    let count = 0
    for (const card of element.querySelectorAll('.docCard')) {
        card.hidden = !card.dataset.source.toLocaleLowerCase('ro').includes(text)
        if (!card.hidden) count++
    }
    element.querySelector('.docNone').hidden = count>0
})
