import argparse
from database import delete_person_by_name, get_all_people


def main():
    parser = argparse.ArgumentParser(description="Delete a person and their embeddings from the database")
    parser.add_argument("--name", help="Name of the person to delete")
    parser.add_argument("--list", action="store_true", help="List all people in the DB")
    args = parser.parse_args()

    if args.list:
        people = get_all_people()
        if not people:
            print("No people in DB.")
            return
        print("People in DB:")
        for pid, name, enabled, created_at in people:
            print(f"- {name} (id={pid}) enabled={enabled} created_at={created_at}")
        return

    if not args.name:
        print("Provide --name or --list. Use -h for help.")
        return

    ok = delete_person_by_name(args.name)
    if ok:
        print(f"Deleted person '{args.name}' and their embeddings.")
    else:
        print(f"Person '{args.name}' not found in DB.")


if __name__ == '__main__':
    main()
