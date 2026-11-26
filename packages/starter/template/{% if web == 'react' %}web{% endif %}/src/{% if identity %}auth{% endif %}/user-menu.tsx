// Top-right account control. Signed out, it starts a redirect sign-in. Signed
// in, it is a WAI-ARIA menu button showing the Microsoft Graph profile photo,
// with an initials fallback, and a sign-out item. Enter, Space and the arrow
// keys open the menu; arrows, Home and End move between items; Escape closes it
// and returns focus; Tab or an outside click closes it.
// WAI-ARIA attribute and DOM event names below are not dictionary words.
// cspell:ignore haspopup pointerdown
import { type AccountInfo, InteractionStatus } from "@azure/msal-browser";
import {
  AuthenticatedTemplate,
  UnauthenticatedTemplate,
  useMsal,
} from "@azure/msal-react";
import {
  type KeyboardEvent,
  type ReactElement,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { LOGIN_REQUEST } from "./msal";

const GRAPH_PHOTO_URL = "https://graph.microsoft.com/v1.0/me/photo/$value";
const FALLBACK_INITIAL = "?";
const MENU_ITEM_SELECTOR = '[role="menuitem"]';
const WORD_SEPARATOR = /\s+/u;

/** First letters of the first and last name parts, e.g. "Ada King Lovelace" gives "AL". */
export function initials(displayName: string): string {
  const words = displayName
    .trim()
    .split(WORD_SEPARATOR)
    .filter((word) => word.length > 0);
  const parts = words.length > 1 ? [words.at(0), words.at(-1)] : [words.at(0)];
  const letters = parts.map((word) => Array.from(word ?? "").at(0) ?? "").join("");
  return letters.toLocaleUpperCase() || FALLBACK_INITIAL;
}

/** Object URL of the user's Graph photo, or null while loading or when there is none. */
function usePhoto(homeAccountId: string): string | null {
  const { instance } = useMsal();
  const [photo, setPhoto] = useState<string | null>(null);

  useEffect(() => {
    const account = instance.getAccount({ homeAccountId });
    if (account === null) {
      return undefined;
    }
    const controller = new AbortController();
    let objectUrl: string | null = null;
    instance
      .acquireTokenSilent({ scopes: LOGIN_REQUEST.scopes, account })
      .then((result) =>
        fetch(GRAPH_PHOTO_URL, {
          headers: { Authorization: `Bearer ${result.accessToken}` },
          signal: controller.signal,
        }),
      )
      .then(async (response) => {
        // Graph answers 404 when the user has no photo.
        if (!response.ok) {
          return;
        }
        const blob = await response.blob();
        if (!controller.signal.aborted) {
          objectUrl = URL.createObjectURL(blob);
          setPhoto(objectUrl);
        }
      })
      .catch(() => {
        // No photo, no consent or offline: the initials stay.
      });
    return () => {
      controller.abort();
      if (objectUrl !== null) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [instance, homeAccountId]);

  return photo;
}

/** Decorative: the menu button carries the accessible name. */
function Avatar({
  name,
  src,
}: Readonly<{ name: string; src: string | null }>): ReactElement {
  if (src === null) {
    return (
      <span aria-hidden="true" className="avatar">
        {initials(name)}
      </span>
    );
  }
  return <img src={src} alt="" className="avatar" />;
}

function SignInButton(): ReactElement {
  const { instance, inProgress } = useMsal();
  const onSignIn = () => {
    instance.loginRedirect(LOGIN_REQUEST).catch(() => {
      console.warn("Sign-in could not start", { code: "sign_in_failed" });
    });
  };
  return (
    <button
      type="button"
      className="button button--primary"
      disabled={inProgress !== InteractionStatus.None}
      onClick={onSignIn}
    >
      Sign in
    </button>
  );
}

function AccountMenu({ account }: Readonly<{ account: AccountInfo }>): ReactElement {
  const { instance } = useMsal();
  const photo = usePhoto(account.homeAccountId);
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuId = useId();
  const name = account.name ?? account.username;

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    menuRef.current?.querySelector<HTMLElement>(MENU_ITEM_SELECTOR)?.focus();
    const closeOnOutsidePointer = (event: PointerEvent) => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", closeOnOutsidePointer);
    return () => document.removeEventListener("pointerdown", closeOnOutsidePointer);
  }, [open]);

  const close = () => {
    setOpen(false);
    buttonRef.current?.focus();
  };
  const onButtonKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
    }
  };
  const onMenuKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(
      menuRef.current?.querySelectorAll<HTMLElement>(MENU_ITEM_SELECTOR) ?? [],
    );
    const active = document.activeElement;
    const index = active instanceof HTMLElement ? items.indexOf(active) : -1;
    const moves: Readonly<Record<string, HTMLElement | undefined>> = {
      ArrowDown: items.at((index + 1) % items.length),
      ArrowUp: items.at((index - 1 + items.length) % items.length),
      Home: items.at(0),
      End: items.at(-1),
    };
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (event.key === "Tab") {
      setOpen(false);
    } else if (event.key in moves) {
      event.preventDefault();
      moves[event.key]?.focus();
    }
  };
  const onSignOut = () => {
    setOpen(false);
    instance.logoutRedirect({ account }).catch(() => {
      console.warn("Sign-out could not start", { code: "sign_out_failed" });
    });
  };

  return (
    <div ref={rootRef} className="user-menu">
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={menuId}
        aria-label={`Account menu for ${name}`}
        className="user-menu__button"
        onClick={() => setOpen((current) => !current)}
        onKeyDown={onButtonKeyDown}
      >
        <Avatar name={name} src={photo} />
        <span aria-hidden="true" className="user-menu__name">
          {name}
        </span>
      </button>
      {open ? (
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label="Account"
          className="menu"
          onKeyDown={onMenuKeyDown}
        >
          <p role="none" className="menu__label">
            {account.username}
          </p>
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            className="menu__item"
            onClick={onSignOut}
          >
            Sign out
          </button>
        </div>
      ) : null}
    </div>
  );
}

export function UserMenu(): ReactElement {
  const { instance } = useMsal();
  const account = instance.getActiveAccount();
  return (
    <>
      <UnauthenticatedTemplate>
        <SignInButton />
      </UnauthenticatedTemplate>
      <AuthenticatedTemplate>
        {account === null ? null : (
          <AccountMenu key={account.homeAccountId} account={account} />
        )}
      </AuthenticatedTemplate>
    </>
  );
}
