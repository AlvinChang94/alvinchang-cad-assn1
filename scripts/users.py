"""Manage campus users.

    python scripts/users.py --campus sit add-staff someone@school.edu.sg "Full Name"
    python scripts/users.py --campus sit promote someone@school.edu.sg      # existing user -> staff
    python scripts/users.py --campus sit demo-accounts                      # staff + student demo logins

Staff accounts can only be created or promoted with this script (it needs AWS
credentials), so nobody can make themselves staff from the website.
Demo account passwords are written to .build/demo-accounts.json (git-ignored).
"""
import argparse

from campus import ensure_user, outputs, save_local, session


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--campus", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add-staff")
    a.add_argument("email")
    a.add_argument("name")
    p = sub.add_parser("promote")
    p.add_argument("email")
    sub.add_parser("demo-accounts")
    args = ap.parse_args()

    if args.cmd == "add-staff":
        pw = ensure_user(args.campus, args.email, "staff", args.name)
        print(f"Staff user {args.email} created. Temporary password: {pw}")
    elif args.cmd == "promote":
        session.client("cognito-idp").admin_add_user_to_group(
            UserPoolId=outputs(args.campus)["UserPoolId"], Username=args.email, GroupName="staff")
        print(f"{args.email} added to the staff group (sign out and in again to pick it up)")
    else:
        accounts = {}
        for email, group, name in [(f"staff.demo@{args.campus}.cels.example.com", "staff", "Demo Staff"),
                                   (f"student.demo@{args.campus}.cels.example.com", "students", "Demo Student"),
                                   (f"student2.demo@{args.campus}.cels.example.com", "students", "Second Student")]:
            accounts[email] = {"group": group, "password": ensure_user(args.campus, email, group, name)}
        path = save_local(f"demo-accounts-{args.campus}.json", accounts)
        print(f"Demo accounts ready; passwords saved to {path}")
        for email, info in accounts.items():
            print(f"    {info['group']:9} {email}")


if __name__ == "__main__":
    main()
