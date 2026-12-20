element.addEventListener('click', event => {
    const button = event.target.closest('button')
    if (!button) return
    if (button.dataset.query) {
        trigger('suggestion', {query:button.dataset.query})
        return
    }
    const repo = button.closest('[data-repo]')?.dataset.repo
    if (!repo) return
    if (button.dataset.op === 'inspectmodel') {
        trigger('inspectmodel', {repo})
        document.querySelector('#filePanel')?.scrollIntoView({block:'start'})
    } else if (button.dataset.op === 'fetchmodel') {
        trigger('fetchmodel', {repo})
        document.querySelector('#transferBar')?.scrollIntoView({block:'start'})
    }
})
