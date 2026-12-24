const form = document.querySelector('#sign-in-form');
const password = document.querySelector('#dashboard-password');
const statusLine = document.querySelector('#sign-in-status');
const submit = form.querySelector('button');

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  submit.disabled = true;
  statusLine.textContent = 'Signing in…';
  try {
    const response = await fetch('/dashboard/session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: password.value }),
    });
    if (response.ok) {
      location.replace('/');
      return;
    }
    statusLine.textContent = response.status === 401
      ? 'Could not sign in with that password.'
      : 'Sign-in is unavailable. Try again shortly.';
  } catch {
    statusLine.textContent = 'Could not reach Relay. Try again.';
  }
  submit.disabled = false;
});
