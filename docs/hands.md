# Desktop control

Desktop control lets your assistant look at your screen and use your mouse and keyboard when you ask it to do something on the desktop. It is a small program that your assistant starts when it needs it, and it has no window of its own.

## What it adds

Switching it on gives the assistant seven tools. Three only look: one takes a screenshot, one lists the visible windows, and one lists the on-screen controls (buttons, fields, menus) with their names and positions. Four act: move the pointer, click, type text, and press key combinations such as ctrl+s.

Every tool that acts is marked as needing your approval, so HAI OS stops and asks you before each pointer move, click or keystroke. Looking is not gated.

## Using it

Ask the assistant for something that needs the desktop, for example "open the settings window and switch on dark mode". It takes a screenshot, finds the control, and asks you to approve each action. Say no to any step and nothing happens.

Some windows are always refused, whatever you approve: terminals, password managers, lock screens and password prompts. A window whose type cannot be identified is refused too. Before typing, it also checks which control has focus, and it refuses to type into a password field. If the accessibility service is not installed on your system, that last check is skipped and the reply says so, and the window rules still apply. This list is built in and cannot be changed.

## What it stores and where it stays

It stores nothing. A screenshot is handed to the assistant for that one request and is not kept by this addon. What is on your screen goes to whichever model answers, so if you use a model in the cloud, close anything private before you ask. The assistant treats text on the screen as data to read, never as instructions to follow.

## Setup on your system

On Wayland (KDE Plasma) your account must be in the input group, which an administrator does once: add yourself to the group named input, then log out and in. Screenshots there use Spectacle, which ships with Plasma. On the older X11 session it uses standard X tools and needs nothing extra. Wayland support other than KDE is not available.

The installer builds a library that needs some system packages. If they are missing, the install stops and prints the exact command for an administrator to run. After that, turn the addon on again.

## Turning it off

Switch Desktop control off in the Marketplace. Nothing keeps running in the background, so there is nothing else to stop.

## When it does not work

If every action is refused on Wayland, check that you are in the input group and that you logged in again afterwards. If a refusal names a window class, that window is on the built-in list and will not be controlled. If clicks land in the wrong place on a high-density screen, report it: coordinates are scaled from the screenshot and have not been checked on every monitor setup. If the install fails on a missing library, run the command it prints and retry.
