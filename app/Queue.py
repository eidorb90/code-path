class EmptyQueueException(Exception):
    pass

class FullQueueException(Exception):
    pass

class WrongQueueDataType(Exception):
    pass

class ArrayQueue:
    def __init__(self):
        self.size = 0
        self.front = 0
        self.rear = 0
        self.capacity = 5
        self.data = [None]  * self.capacity
        self.dynamic = True


    def length(self):
        return self.size

    def is_empty(self):
        return self.size == 0

    def is_full(self):
        return self.size == self.capacity

    def first(self):
        if self.is_empty():
            raise EmptyQueueException("Queue is empty")
        return self.data[self.front]

    def last(self):
        if self.is_empty():
            raise EmptyQueueException("Queue is empty")
        return self.data[self.rear - 1]

    def enqueue(self, value):
        if self.is_full():
            if self.dynamic:
                self._resize(self.capacity * 2)
            else:
                raise FullQueueException("Queue is full and queue is set to not be resizable (set queue.dynamic = True to enable automic resizing)")
        self.data[self.rear] = value
        self.rear = (self.rear + 1) % self.capacity
        self.size += 1

    def dequeue(self):
        if self.is_empty():
            raise EmptyQueueException("Queue is empty")
        value = self.data[self.front]
        self.data[self.front] = None
        self.front = (self.front + 1) % self.capacity
        self.size -= 1
        return value

    def _resize(self, new_capacity):
        new_data = [None] * new_capacity
        for i in range(self.size):
            new_data[i] = self.data[(self.front + i) % self.capacity]
        self.data = new_data
        self.capacity = new_capacity
        self.front = 0
        self.rear = self.size

    def __str__(self) -> str:
        return str(self.data)

class GitRepoQueue(ArrayQueue):

    def enqueue(self, value):
        if self.is_full():
            if self.dynamic:
                self._resize(self.capacity * 2)
            else:
                raise FullQueueException("Queue is full and queue is set to not be resizable (set queue.dynamic = True to enable automic resizing)")
        self.data[self.rear] = value
        self.rear = (self.rear + 1) % self.capacity
        self.size += 1
 