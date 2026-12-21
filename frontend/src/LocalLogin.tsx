import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { auth } from './supabase';

export default function LocalLogin() {
  const [register, setRegister] = useState(false);
  const login = useMutation({
    mutationFn: async (form: HTMLFormElement) => {
      if (!auth) throw new Error('Local sign-in is unavailable.');
      const fields = new FormData(form);
      const credentials = {
        email: String(fields.get('email')).trim(),
        password: String(fields.get('password')),
      };
      const result = register
        ? await auth.signUp(credentials)
        : await auth.signInWithPassword(credentials);
      if (result.error) throw result.error;
      if (!result.data.session)
        throw new Error('Session unavailable. Check the local Auth settings.');
    },
  });
  return (
    <form
      className="project-form"
      onSubmit={(event) => {
        event.preventDefault();
        login.mutate(event.currentTarget);
      }}
    >
      <label>
        Email
        <input name="email" type="email" autoComplete="email" required />
      </label>
      <label>
        Password
        <input
          name="password"
          type="password"
          minLength={8}
          autoComplete={register ? 'new-password' : 'current-password'}
          required
        />
      </label>
      {login.error && <p role="alert">{login.error.message}</p>}
      <button className="button primary" disabled={login.isPending}>
        {register ? 'Create local account' : 'Sign in'}
      </button>
      <button
        className="button secondary"
        type="button"
        disabled={login.isPending}
        onClick={() => {
          login.reset();
          setRegister(!register);
        }}
      >
        {register ? 'Use an existing account' : 'Register a new account'}
      </button>
    </form>
  );
}
