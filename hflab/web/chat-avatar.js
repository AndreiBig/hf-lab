const portrait = element.querySelector('.portrait')
function chooseAvatar(value) {
    portrait.dataset.avatar = value
    for (const button of portrait.querySelectorAll('[data-face]')) {
        button.setAttribute('aria-pressed', String(button.dataset.face === value))
    }
}
if (localStorage.getItem('lab.avatar') === 'lyra') chooseAvatar('lyra')
portrait.addEventListener('click', event => {
    const button = event.target.closest('[data-face]')
    if (!button) return
    chooseAvatar(button.dataset.face)
    localStorage.setItem('lab.avatar', button.dataset.face)
})
