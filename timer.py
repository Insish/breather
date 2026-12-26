import time

def format_time(second_left: int) -> str:
    total_minutes = second_left // 60
    remaining_seconds = second_left % 60
    return f'{total_minutes:02d}:{remaining_seconds:02d}'

def countdown(total_seconds: int):
    for second_left in range(total_seconds, -1, -1):
        print (format_time(second_left), end='\r')

        if second_left > 0:
            time.sleep(1)

if __name__ == '__main__':
    total_seconds = int(input ("seconds: "))

    countdown(3)
    print()
    countdown(2)
